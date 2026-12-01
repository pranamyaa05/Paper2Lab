import math
import numpy as np
import pytest
from backend.models import pendulum, indicator, neuron, ph_from_excess, REST
from backend.schemas import PendulumParams, IndicatorParams, NeuronParams, Addition

def test_small_angle_period_reference():
    result = pendulum(PendulumParams(length=1, angle=1, damping=0))
    assert result['summary']['smallAnglePeriod'] == pytest.approx(2.00606668071)
    assert result['summary']['measuredPeriod'] == pytest.approx(2 * math.pi / math.sqrt(9.81), rel=3e-5)

def test_large_amplitude_matches_elliptic_integral():
    from scipy.special import ellipk
    result = pendulum(PendulumParams(length=1.5, angle=75, damping=0))
    exact = 4 * math.sqrt(1.5 / 9.81) * ellipk(math.sin(math.radians(75) / 2) ** 2)
    assert result['summary']['measuredPeriod'] == pytest.approx(exact, rel=1e-7)

def test_mass_independent_period_and_linear_energy():
    light = pendulum(PendulumParams(mass=1))['summary']
    heavy = pendulum(PendulumParams(mass=4))['summary']
    assert light['measuredPeriod'] == pytest.approx(heavy['measuredPeriod'])
    assert heavy['initialEnergy'] == pytest.approx(4 * light['initialEnergy'])

def test_zero_angle_rest():
    r = pendulum(PendulumParams(angle=0))
    assert r['summary']['measuredPeriod'] is None
    assert all(row['energy'] == 0 and row['value'] == 0 for row in r['series'])

def test_energy_conservation_and_dissipation():
    undamped = pendulum(PendulumParams(damping=0))
    energies = [row['energy'] for row in undamped['series']]
    assert max(energies) - min(energies) < 1e-7
    damped = pendulum(PendulumParams(damping=0.2))
    energy = np.array([row['energy'] for row in damped['series']])
    assert np.max(np.diff(energy)) < 1e-9
    assert energy[-1] < 0.02 * energy[0]

@pytest.mark.parametrize('excess, expected', [(0, 7), (0.01, 2), (-0.01, 12), (1e-12, 6.9999978285)])
def test_water_charge_balance(excess, expected):
    assert ph_from_excess(excess) == pytest.approx(expected, abs=1e-8)

def test_acid_base_symmetry():
    for excess in [1e-10, 1e-7, 1e-5, 0.001]:
        assert ph_from_excess(excess) + ph_from_excess(-excess) == pytest.approx(14)

def test_equivalence_and_volume_conservation():
    r = indicator(IndicatorParams(additions=[Addition(reagent='base', volume=25, concentration=.01)]))
    assert r['summary']['ph'] == pytest.approx(7)
    assert r['summary']['volume'] == 50
    assert r['summary']['acidMmol'] == r['summary']['baseMmol'] == .25
    assert r['summary']['color'] == 'Colorless'

def test_color_transition_and_reversibility():
    additions = [Addition(reagent='base', volume=25.05, concentration=.01)]
    pink = indicator(IndicatorParams(additions=additions))
    assert 8.2 < pink['summary']['ph'] < 10
    assert pink['summary']['color'] == 'Pale pink'
    reverted = indicator(IndicatorParams(additions=additions + [Addition(reagent='acid', volume=.1, concentration=.01)]))
    assert reverted['summary']['ph'] < 7
    assert reverted['summary']['color'] == 'Colorless'
    assert reverted['series'][1]['volume'] == pytest.approx(50.05)
    assert reverted['series'][1]['baseMmol'] == pytest.approx(.2505)

def test_dilution_concentration_accounted_for():
    r = indicator(IndicatorParams(additions=[Addition(reagent='base', volume=25, concentration=.001)]))
    assert r['summary']['ph'] == pytest.approx(-math.log10((.00025-.000025)/.05), abs=1e-8)

@pytest.fixture(scope='module')
def neuron_runs():
    return {key: neuron(params) for key, params in {
        'rest': NeuronParams(stimulus=0), 'weak': NeuronParams(stimulus=.15),
        'strong': NeuronParams(), 'slow': NeuronParams(myelinated=False),
        'recovery': NeuronParams(paired=True, interval=8),
        'recovered': NeuronParams(paired=True, interval=40),
    }.items()}

def test_resting_equilibrium(neuron_runs):
    assert abs(REST - REST ** 3 / 3 - (REST + .7) / .8) < 1e-12
    assert max(abs(row['value'] - REST) for row in neuron_runs['rest']['series']) < 1e-8

def test_excitation_threshold(neuron_runs):
    assert neuron_runs['weak']['summary']['spikes'] == 0
    assert not neuron_runs['weak']['summary']['propagated']
    assert neuron_runs['strong']['summary']['spikes'] == 1
    assert neuron_runs['strong']['summary']['propagated']

def test_propagation_emerges_with_delay(neuron_runs):
    series = neuron_runs['strong']['series']
    arrivals = [next(row['t'] for row in series if row['state'][i] > 0) for i in range(3, 24)]
    assert all(a < b for a, b in zip(arrivals, arrivals[1:]))
    assert neuron_runs['slow']['summary']['transit'] > neuron_runs['strong']['summary']['transit']

def test_refractory_like_response(neuron_runs):
    assert neuron_runs['recovery']['summary']['spikes'] == 1
    assert neuron_runs['recovered']['summary']['spikes'] == 2

def test_numerical_finiteness(neuron_runs):
    for result in neuron_runs.values():
        states = np.array([row['state'] for row in result['series']])
        assert np.isfinite(states).all()
        assert states.min() > -3 and states.max() < 3
