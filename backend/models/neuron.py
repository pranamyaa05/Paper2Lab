import math
import numpy as np
from scipy.integrate import solve_ivp
from ..schemas import NeuronParams

REST = -1.199408035244035

def neuron(p: NeuronParams) -> dict:
    n = 24
    coupling = 1.5 if p.myelinated else 0.5
    y = np.concatenate([np.full(n, REST), np.full(n, (REST + 0.7) / 0.8)])
    # Split at stimulus discontinuities; each adaptive solve sees a constant input.
    bounds = sorted(set([0., 5., 5. + p.stimulusDuration, 100.] + ([5. + p.interval, 5. + p.interval + p.stimulusDuration] if p.paired else [])))
    pieces = []
    for start, end in zip(bounds, bounds[1:]):
        pulse = (5 <= start < 5 + p.stimulusDuration) or (p.paired and 5 + p.interval <= start < 5 + p.interval + p.stimulusDuration)
        def derivative(t, z):
            u, v = z[:n], z[n:]
            lap = np.concatenate(([u[0]], u[:-1])) + np.concatenate((u[1:], [u[-1]])) - 2 * u
            du = u - u ** 3 / 3 - v + coupling * lap
            if pulse:
                du[p.stimulusPosition:p.stimulusPosition+3] += p.stimulus
            return np.concatenate([du, (u + 0.7 - 0.8 * v) / 12.5])
        sol = solve_ivp(derivative, [start, end], y, dense_output=True, rtol=1e-7, atol=1e-9, max_step=0.1)
        if not sol.success:
            raise RuntimeError('Neuron integration failed')
        pieces.append((start, end, sol.sol))
        y = sol.y[:, -1]
    times = np.linspace(0, 100, 1001)
    states = np.empty((2 * n, len(times)))
    for start, end, dense in pieces:
        mask = (times >= start) & (times <= end)
        states[:, mask] = dense(times[mask])
    arrivals = [float(times[np.flatnonzero(states[i] > 0)[0]]) if np.any(states[i] > 0) else None for i in range(n)]
    spikes = int(np.sum((states[p.stimulusPosition, :-1] <= 0) & (states[p.stimulusPosition, 1:] > 0)))
    terminal, first = arrivals[-1], arrivals[p.stimulusPosition]
    series = [dict(t=float(t), value=float(states[p.stimulusPosition, i]), secondary=float(states[n + p.stimulusPosition, i]),
                   comparison=float(states[n - 1, i]), state=states[:n, i].tolist(), recoveryState=states[n:, i].tolist()) for i, t in enumerate(times)]
    return dict(experiment='neuron', parameters=p.model_dump(), series=series, engine='SciPy · FHN cable',
                summary=dict(spikes=spikes, propagated=terminal is not None, arrival=terminal,
                             transit=terminal - first if terminal is not None and first is not None else None,
                             coupling=coupling, peak=float(np.max(states[p.stimulusPosition])), resting=REST, compartments=n))
