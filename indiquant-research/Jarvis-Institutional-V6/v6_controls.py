import json,sqlite3,datetime,math
from contextlib import closing
from pathlib import Path
from zoneinfo import ZoneInfo
from v6_engine import ROOT
UTC=datetime.timezone.utc
def gate(e,config,now=None):
 now=now or datetime.datetime.now(UTC); reasons=[]
 offset=config.get('verified_clock_offset_seconds')
 if offset is None or abs(e['clock_offset_seconds']-offset)>30:reasons.append('Unverified broker clock')
 else:
  try:
   import pandas as pd
   close=pd.Timestamp(e['bar_clock']).to_pydatetime()-datetime.timedelta(seconds=offset)+datetime.timedelta(minutes=15)
   age=(now-close).total_seconds()
   if not 0<=age<=1200:reasons.append('Closed bar stale or future')
  except Exception:reasons.append('Invalid timestamp')
 try:
  active=any(now.astimezone(ZoneInfo(z)).weekday()<5 and start<=now.astimezone(ZoneInfo(z)).hour<end for z,start,end in [('Europe/London',8,12),('America/New_York',8,12)])
  if not active:reasons.append('Outside research session')
 except Exception:reasons.append('Timezone database unavailable')
 cal=config.get('calendar',{})
 try:
  stamp=datetime.datetime.fromisoformat(cal['verified_at'])
  if not 0<=(now-stamp).total_seconds()<=86400:raise ValueError()
  if not cal.get('coverage_complete'):raise ValueError()
  for item in cal['events']:
   t=datetime.datetime.fromisoformat(item['utc'])
   if abs((t-now).total_seconds())<=1800:reasons.append('News blackout')
 except Exception:reasons.append('Verified economic calendar unavailable')
 if e.get('open_positions',1)!=0:reasons.append('Existing open position')
 if e.get('currency')!='USD':reasons.append('Non-USD account')
 reasons.extend(['Funded-account rules not verified','Forward validation incomplete','Genuine exchange order flow unavailable'])
 return reasons
def plan(entry,stop,target,contract=100,step=.01,minlot=.01,budget=25,spread=.15,fee=8,slippage=.03):
 if not all(math.isfinite(a) for a in [entry,stop,target,contract,step,minlot,budget,spread,fee,slippage]):return {'valid':False,'reason':'Invalid inputs'}
 if min(contract,step,minlot,budget)<=0 or min(spread,fee,slippage)<0 or (entry-stop)*(target-entry)<=0:return {'valid':False,'reason':'Invalid geometry or costs'}
 riskunit=(abs(entry-stop)+spread+slippage)*contract+fee
 qty=math.floor((min(25,budget)/riskunit)/step+1e-10)*step
 risk=qty*riskunit;reward=qty*((abs(target-entry)-spread-slippage)*contract-fee)
 rr=reward/risk if risk else 0
 return dict(valid=qty>=minlot and rr>=2 and spread<=abs(entry-stop)*.15,lots=round(qty,8),risk=round(risk,2),reward=round(reward,2),rr=round(rr,3),reason='Hypothetical only')
def journal(e,db=None):
 db=db or ROOT/'v6_journal.sqlite'
 with closing(sqlite3.connect(db)) as c, c:
  c.execute('CREATE TABLE IF NOT EXISTS observations (bar TEXT PRIMARY KEY, observed TEXT, payload TEXT)')
  cur=c.execute('INSERT OR IGNORE INTO observations VALUES (?,?,?)',(e['bar_clock'],e['observed_utc'],json.dumps(e,allow_nan=False)))
  return cur.rowcount==1
def config():
 p=ROOT/'v6_config.json'
 return json.loads(p.read_text()) if p.exists() else {}

