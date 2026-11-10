"""Independent intraday-alpha project readiness. No daily-volume projection or trades."""
from datetime import datetime,timezone
VERSION='intraday_alpha_research_v1'
def readiness(minute_status,now=None):
 return {'version':VERSION,'status':'waiting_for_complete_intraday_history','mode':'research_project','enabled_for_execution':False,'orders_created':0,'checked_at':(now or datetime.now(timezone.utc)).isoformat(),'observed_coverage':minute_status.get('coverage','unknown'),'daily_volume_projection_used':False,'requirements':['verified_complete_closed_period_bars','historical_same_clock_volume_baseline','source_timestamp_and_available_at','point_in_time_universe_and_corporate_actions','independent_shadow_ledger_and_T1_costs'],'next_milestone':'Validate a complete minute-history source before writing or enabling a new intraday entry strategy'}
