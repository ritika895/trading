import datetime as dt,math
from zoneinfo import ZoneInfo
def trading_day(now):
 n=now.astimezone(ZoneInfo('America/New_York'))
 return (n.date()+dt.timedelta(days=int(n.hour>=17))).isoformat()
def assess(balance,equity,day_reference,highest_closed,positions,trades_today,planned_risk,variant='starter',verified=False):
 vals=[balance,equity,day_reference,highest_closed,planned_risk]
 if not all(isinstance(v,(int,float)) and math.isfinite(v) for v in vals):return {'allowed':False,'reasons':['Missing or invalid account state']}
 if variant not in ['starter','standard']:return {'allowed':False,'reasons':['Unknown account variant']}
 # Conservative internal reference; exact firm watermark/floor must be reconciled separately.
 trailing=highest_closed-(250 if variant=='starter' else 300)
 daily=day_reference-150
 internal=day_reference-45
 floor=max(trailing,daily,internal)
 floating=max(0,balance-equity)
 reasons=[]
 if not verified:reasons.append('Account history and firm rules not reconciled')
 if positions!=0:reasons.append('Existing account position')
 if trades_today>=5:reasons.append('Daily trade count exhausted')
 if planned_risk<=0 or planned_risk>25:reasons.append('Invalid planned risk')
 if equity-planned_risk<=floor:reasons.append('Insufficient remaining risk headroom')
 if floating+planned_risk>=50:reasons.append('Guardian Shield buffer insufficient')
 return dict(allowed=not reasons,reasons=reasons,internal_floor=internal,daily_floor=daily,trailing_proxy_floor=trailing,floating_loss=floating,remaining_headroom=max(0,equity-floor))
