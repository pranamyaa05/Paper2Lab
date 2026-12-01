import math
import numpy as np
from scipy.integrate import solve_ivp
from ..schemas import PendulumParams

def pendulum(p: PendulumParams) -> dict:
    theta0 = math.radians(p.angle)
    def derivative(t, y):
        return [y[1], -p.gravity / p.length * math.sin(y[0]) - p.damping * y[1]]
    def crossing(t, y):
        return y[0]
    crossing.direction = -1
    solution = solve_ivp(derivative, [0, 24], [theta0, p.initialVelocity], t_eval=np.linspace(0, 24, 601),
                         events=crossing, rtol=1e-9, atol=1e-11, max_step=0.04)
    if not solution.success:
        raise RuntimeError('Pendulum integration failed')
    theta, omega = solution.y
    kinetic = 0.5 * p.mass * p.length ** 2 * omega ** 2
    potential = p.mass * p.gravity * p.length * (1 - np.cos(theta))
    energy = kinetic + potential
    t0 = 2 * math.pi * math.sqrt(p.length / p.gravity)
    events = solution.t_events[0]
    period = float(events[1] - events[0]) if len(events) >= 2 and (p.angle != 0 or p.initialVelocity != 0) else None
    series = [dict(t=float(t), value=float(math.degrees(theta[i])), secondary=float(omega[i]),
                   kinetic=float(kinetic[i]), potential=float(potential[i]), energy=float(energy[i]),
                   comparison=(theta0 * math.cos(math.sqrt(p.gravity / p.length) * t) + p.initialVelocity / math.sqrt(p.gravity / p.length) * math.sin(math.sqrt(p.gravity / p.length) * t)) * 180 / math.pi)
              for i, t in enumerate(solution.t)]
    return dict(experiment='pendulum', parameters=p.model_dump(), series=series, engine='SciPy · RK45',
                summary=dict(smallAnglePeriod=t0, measuredPeriod=period, initialEnergy=float(energy[0]),
                             finalEnergy=float(energy[-1]), periodDifference=(period / t0 - 1) * 100 if period else None))
