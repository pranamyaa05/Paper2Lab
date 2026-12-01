import math
import pytest
from backend.models import pendulum, indicator, neuron
from backend.schemas import PendulumParams, IndicatorParams, NeuronParams, Addition
from backend.validation import validate_result
from backend.sampling import snapshot

def test_nonzero_velocity_initial_state_and_energy():
    p=PendulumParams(angle=0,initialVelocity=.7,damping=0,mass=2,length=1.2)
    r=pendulum(p)
    assert r['series'][0]['secondary']==.7
    assert r['summary']['initialEnergy']==pytest.approx(.5*2*1.2**2*.7**2)
    assert r['series'][1]['value']>0
    assert r['summary']['measuredPeriod'] is not None
    assert abs(r['summary']['finalEnergy']-r['summary']['initialEnergy'])<1e-7

def test_signed_release_symmetry():
    left=pendulum(PendulumParams(angle=-42,initialVelocity=-.2))
    right=pendulum(PendulumParams(angle=42,initialVelocity=.2))
    for a,b in zip(left['series'],right['series']):
        assert a['value']==pytest.approx(-b['value'],abs=1e-8)
        assert a['energy']==pytest.approx(b['energy'],abs=1e-8)

def test_small_angle_reference_honors_initial_velocity():
    p=PendulumParams(angle=0,initialVelocity=.01,damping=0)
    r=pendulum(p)
    for row in r['series'][:30]:
        expected=math.degrees(p.initialVelocity/math.sqrt(p.gravity/p.length)*math.sin(math.sqrt(p.gravity/p.length)*row['t']))
        assert row['comparison']==pytest.approx(expected)
        assert row['value']==pytest.approx(expected,abs=2e-6)

def test_display_snapshot_interpolation_and_discrete_chemistry():
    result=pendulum(PendulumParams())
    point=snapshot(result,.02)
    assert point['t']==.02
    assert point['value']==pytest.approx((result['series'][0]['value']+result['series'][1]['value'])/2)
    chemistry=indicator(IndicatorParams(additions=[Addition(reagent='base',volume=25,concentration=.01)]))
    assert snapshot(chemistry,25)['value']==7

def test_hydrogen_hydroxide_autoionization_at_each_addition():
    r=indicator(IndicatorParams(additions=[Addition(reagent='base',volume=25,concentration=.01),Addition(reagent='base',volume=.05,concentration=.01)]))
    for row in r['series']:
        assert row['hydrogen']*row['hydroxide']==pytest.approx(1e-14,rel=1e-12)
    assert r['series'][1]['hydrogen']==pytest.approx(1e-7)

def test_duration_and_location_are_actual_equation_inputs():
    short=neuron(NeuronParams(stimulus=1,stimulusDuration=.25))
    long=neuron(NeuronParams(stimulus=1,stimulusDuration=3))
    assert short['summary']['spikes']==0
    assert long['summary']['spikes']>=1
    shifted=neuron(NeuronParams(stimulusPosition=12,stimulusDuration=2.125))
    assert shifted['summary']['propagated'] is True
    assert shifted['summary']['transit']<neuron(NeuronParams())['summary']['transit']
    assert all(check['passed'] for check in validate_result(shifted))
    for row in shifted['series']:
        assert row['value']==row['state'][12]
        assert row['secondary']==row['recoveryState'][12]
        assert len(row['recoveryState'])==24

@pytest.mark.parametrize('parameters',[{'stimulusPosition':1.5},{'stimulusPosition':True},{'stimulusPosition':24},{'stimulusDuration':0},{'paired':True,'interval':2,'stimulusDuration':3}])
def test_unsupported_stimulus_parameters_are_rejected(parameters):
    with pytest.raises(ValueError):NeuronParams(**parameters)
