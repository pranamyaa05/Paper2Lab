"""Runtime invariants, separate from the independent reference test suite."""
import math

def validate_result(result: dict) -> list[dict]:
    rows, summary, p = result['series'], result['summary'], result['parameters']
    checks = []
    def check(name, passed, detail):
        checks.append(dict(name=name, passed=bool(passed), detail=detail))
    check('Finite numerical state', all(math.isfinite(row['value']) and math.isfinite(row['secondary']) for row in rows), 'Every reported state must be finite.')
    if result['experiment'] == 'pendulum':
        energies = [r['energy'] for r in rows]
        scale = max(1, energies[0])
        check('Mechanical energy balance', all(b <= a + 1e-7 * scale for a,b in zip(energies,energies[1:])), 'Nonnegative damping cannot increase mechanical energy.')
        if p['damping'] == 0:
            check('Conservative limit', max(energies) - min(energies) < 1e-6 * scale, 'Undamped energy drift remains below numerical tolerance.')
    elif result['experiment'] == 'indicator':
        expected_volume = p['initialVolume'] + sum(a['volume'] for a in p['additions'])
        check('Volume conservation', abs(summary['volume'] - expected_volume) < 1e-9, 'Final volume equals initial volume plus all additions.')
        h = 10 ** -summary['ph']
        excess = (summary['acidMmol'] - summary['baseMmol']) / summary['volume']
        check('Charge balance including water', abs(h - 1e-14 / h - excess) < 1e-10, 'Calculated hydrogen and hydroxide concentrations satisfy the strong-ion balance.')
    else:
        check('Bounded cable state', all(len(r['state']) == 24 and all(math.isfinite(u) and abs(u) < 4 for u in r['state']) for r in rows), 'All 24 compartment potentials remain finite and within the reduced model range.')
        origin = p.get('stimulusPosition', 0)
        check('Trace and spatial state agree', all(abs(r['state'][origin] - r['value']) < 1e-12 and abs(r['state'][-1] - r['comparison']) < 1e-12 for r in rows), 'Plotted endpoints are the same state used by the 3D axon.')
    return checks
