"""Regenerate compact cross-engine fixtures using the SciPy/Python engines."""
import json
from pathlib import Path
from backend.models import pendulum, neuron, indicator
from backend.schemas import PendulumParams, NeuronParams, IndicatorParams, Addition

def main():
    runs = [
        pendulum(PendulumParams()), pendulum(PendulumParams(angle=75, damping=0)),
        indicator(IndicatorParams(additions=[Addition(reagent='base',volume=25.05,concentration=.01)])),
        neuron(NeuronParams()), neuron(NeuronParams(myelinated=False)),
        neuron(NeuronParams(paired=True, interval=40)),
        pendulum(PendulumParams(angle=-40,initialVelocity=.7,damping=.03)),
        pendulum(PendulumParams(angle=0,initialVelocity=-.7,damping=.1)),
        neuron(NeuronParams(stimulusPosition=12,stimulusDuration=2.125)),
    ]
    fixtures = []
    for run in runs:
        series = run.pop('series')
        run['samples'] = [series[i] for i in sorted(set([0,len(series)//10,len(series)//4,len(series)//2,len(series)-1]))]
        fixtures.append(run)
    path = Path(__file__).resolve().parents[1] / 'src/science/reference-fixtures.json'
    path.write_text(json.dumps(fixtures, indent=2), encoding='utf-8')
    print(f'Wrote {len(fixtures)} reference cases to {path}')

if __name__ == '__main__':
    main()
