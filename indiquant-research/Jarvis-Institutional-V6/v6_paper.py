import sqlite3,datetime as dt,json,math
from contextlib import closing
from v6_engine import ROOT
from v6_controls import plan
def cycle(e,db=None):
 # Paper-only sampled quote simulation; no orders, no claim of tick-perfect fills.
 db=db or ROOT/'v6_paper.sqlite'
 now=dt.datetime.fromisoformat(e['observed_utc'])
 with closing(sqlite3.connect(db)) as c,c:
  c.execute('CREATE TABLE IF NOT EXISTS trades (id INTEGER PRIMARY KEY, bar TEXT UNIQUE, opened TEXT, side INTEGER, entry REAL, stop REAL, target REAL, lots REAL, risk REAL, closed TEXT, pnl REAL, reason TEXT)')
  c.execute('CREATE TABLE IF NOT EXISTS seen (bar TEXT PRIMARY KEY)')
  bid,ask=float(e['bid']),float(e['ask'])
  if not 0<bid<=ask:raise ValueError('Invalid quote')
  # Unverified timestamps: record observations only, never invent a fill.
  from v6_controls import config
  offset=config().get('verified_clock_offset_seconds')
  if offset is None or abs(e['clock_offset_seconds']-offset)>30:
   return {'status':'BLOCKED: broker clock not verified','completed':c.execute('SELECT count(*) FROM trades WHERE closed IS NOT NULL').fetchone()[0]}
  import pandas as pd
  close=pd.Timestamp(e['bar_clock']).to_pydatetime()-dt.timedelta(seconds=offset)+dt.timedelta(minutes=15)
  if not 0<=(now-close).total_seconds()<=1200:return {'status':'BLOCKED: stale closed bar'}
  if not str(e.get('server','')).lower().endswith('demo'):return {'status':'BLOCKED: demo server required'}
  from v6_account_risk import trading_day
  day=trading_day(now)
  rows=c.execute('SELECT id,opened,side,entry,stop,target,lots FROM trades WHERE closed IS NULL').fetchall()
  for id,opened,side,entry,stop,target,lots in rows:
   mark=bid if side==1 else ask
   reason='stop' if side*(mark-stop)<=0 else 'target' if side*(mark-target)>=0 else 'timeout' if (now-dt.datetime.fromisoformat(opened)).total_seconds()>=10800 else None
   if reason:
    pnl=side*(mark-entry)*lots*e['contract_size']-lots*(8+.03*e['contract_size'])
    c.execute('UPDATE trades SET closed=?,pnl=?,reason=? WHERE id=?',(now.isoformat(),pnl,reason,id))
  # Once per closed bar, including rejected observations.
  new=c.execute('INSERT OR IGNORE INTO seen VALUES (?)',(e['bar_clock'],)).rowcount
  closed=c.execute('SELECT opened,closed,pnl FROM trades WHERE closed IS NOT NULL ORDER BY closed').fetchall()
  bal=5000+sum(a[2] for a in closed);peak=5000;running=5000
  for a in closed:running+=a[2];peak=max(peak,running)
  daily=sum(a[2] for a in closed if trading_day(dt.datetime.fromisoformat(a[1]))==day)
  count=sum(trading_day(dt.datetime.fromisoformat(a[0]))==day for a in closed)
  # Strictly research-only; incomplete calendar/session prevents new paper fills.
  from v6_controls import gate
  blockers=[a for a in gate(e,config(),now) if a not in ['Funded-account rules not verified','Forward validation incomplete','Genuine exchange order flow unavailable']]
  if new and not rows and not blockers and count<5 and daily>-45 and bal>peak-250:
   side=1 if e.get('primary_long') else -1 if e.get('primary_short') else 0
   if side:
    entry=ask if side==1 else bid
    stop=min(e['low'],e['vah'])-.01 if side==1 else max(e['high'],e['val'])+.01
    target=e.get('range_high' if side==1 else 'range_low')
    if target is not None:
     p=plan(entry,stop,target,contract=e['contract_size'],step=e['lot_step'],minlot=e['lot_min'],budget=min(25,45+daily,bal-(peak-250)),spread=ask-bid)
     if p['valid']:c.execute('INSERT INTO trades (bar,opened,side,entry,stop,target,lots,risk) VALUES (?,?,?,?,?,?,?,?)',(e['bar_clock'],now.isoformat(),side,entry,stop,target,p['lots'],p['risk']))
  return {'status':'Sampled paper quotes only','blockers':blockers,'completed':len(closed),'net':round(bal-5000,2),'open':c.execute('SELECT count(*) FROM trades WHERE closed IS NULL').fetchone()[0]}
