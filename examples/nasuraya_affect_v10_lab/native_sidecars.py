"""Run actual pinned pure modules with a synthetic physical-owner fixture."""
from types import SimpleNamespace as NS
from math import isfinite
import paths
from interoception_v07 import SensoryRoutes
from cognitive_workspace_v07 import EnvironmentBrain,CognitiveEvent,Goal,Observation
from decision_core import DecisionCore, Action, Consequence

DT=.1
def owner():
    joints=('hip','knee','ankle')
    return NS(state=NS(time_s=0.,feet_m={'L':[0,0,0],'R':[0,0,0]},tail_angle_rad=0.),
       body=NS(state=NS(fuel_J=160000.,reserve_J=200000.,free_water_L=2.,heat_J=45000.,
                        fatigue={x+'_'+d:.1 for x in joints for d in ('L','R')})),
       coupling=NS(gas=NS(usable_o2_L=2.1,co2_store_L=.18)))

def synthetic_realized(p,t,q,blocked=False):
    p.state.time_s=t
    hazards={x+'_'+d:q if d=='L' else q*.25 for x in ('hip','knee','ankle') for d in ('L','R')}
    hazards['tail']=q*.1
    return {'t_s':t,'ledger':{'dt_s':DT},'motor':{'regional_hazard':hazards},
            'contact':{'by_foot_N':{'L':240.,'R':260.}},'balance':{'capture_margin_m':.1 if not blocked else -.02}}

def cognitive(brain,t,i,blocked):
    body=dict(sampled_at_s=t,critical=blocked,optional_pause=False,valid=True,protective=blocked,
              source='V06_physical_owner',phase='fixture',body_tick=i)
    o=Observation(f'fixture{i}','surface_A',int(not blocked),'fixture_probe',i,t,f'raw-{i}',.9)
    return brain.step(CognitiveEvent(f'c{i}',t,Goal(),(o,)),body)

def cognition_card(result,routes,decision):
    # This accessor consumes native broadcast evidence, not just the shared flag.
    if not isinstance(routes,dict) or not isinstance(decision,dict):
        return dict(scope='synthetic_diagnostic',visible=False,reason='missing',action_authorized=False)
    t=result['time_s'];body=result['body_observation']
    ids=result['attention']['accessible_ids'];pack=result['packet']
    actual=bool(pack) and ids==[k['id'] for k in pack] and all(x==ids for x in result['consumer_ids'].values())
    route_t=routes.get('sampled_at_s')
    lowpass=routes.get('ascending_route_proxies',{})
    well_formed=(routes.get('source')=='realized_V06_owner_frame' and type(route_t) in (float,int)
       and isfinite(route_t) and type(lowpass) is dict
       and all(type(lowpass.get(k)) in (int,float) and isfinite(lowpass[k]) and 0<=lowpass[k]<=1
               for k in ('pain_L','pain_R','gas_stress','resource_stress','tail_hazard')))
    fresh=well_formed and abs(route_t-t)<=1e-8
    good=(actual and fresh and body['valid'] and not (body['critical'] or body['protective'] or body['optional_pause'])
          and decision.get('selected_action')=='diagnostic-wait')
    # No mapping stress or pain to pleasure, only a context clue and independent veto.
    return dict(scope='synthetic_diagnostic',visible=good,
        reason='fresh' if good else 'unavailable_stale_or_body_veto',
        owner_side_preserved=(None if not well_formed else lowpass['pain_L']>=lowpass['pain_R']),
        action_authorized=False,diagnostic_decision_only=True)

def decision_probe(hazard):
    # Same options irrespective of affect/long-term preference, no actuation.
    high=Action('probe-high', (Consequence(1.,.92,.8,confidence=.5),),evidence_confidence=.7)
    safe=Action('diagnostic-wait',(Consequence(1.,.1 if not hazard else .91,.3,confidence=.9),))
    return DecisionCore().decide((high,safe)).to_dict()
