import math
from ..schemas import IndicatorParams

def ph_from_excess(excess: float) -> float:
    root = math.sqrt(excess ** 2 + 4e-14)
    hydrogen = (excess + root) / 2 if excess >= 0 else 2e-14 / (root - excess)
    return -math.log10(hydrogen)

def indicator(p: IndicatorParams) -> dict:
    volume = p.initialVolume
    acid = volume / 1000 * p.initialConcentration
    base = 0.0
    series = []
    def record():
        ph = ph_from_excess((acid - base) / (volume / 1000))
        series.append(dict(t=volume - p.initialVolume, value=ph, secondary=(base - acid) * 1000,
                           volume=volume, fraction=1 / (1 + 10 ** (9.4 - ph)), acidMmol=acid * 1000, baseMmol=base * 1000, hydrogen=10 ** -ph, hydroxide=10 ** (ph-14)))
    record()
    for addition in p.additions:
        volume += addition.volume
        if addition.reagent == 'acid':
            acid += addition.volume / 1000 * addition.concentration
        else:
            base += addition.volume / 1000 * addition.concentration
        record()
    last = series[-1]
    ph = last['value']
    return dict(experiment='indicator', parameters=p.model_dump(), series=series, engine='Python · charge balance',
                summary=dict(ph=ph, volume=volume, acidMmol=acid * 1000, baseMmol=base * 1000,
                             hydrogen=last['hydrogen'], hydroxide=last['hydroxide'], fraction=last['fraction'], excessMmol=(base - acid) * 1000,
                             color='Colorless' if ph < 8.2 else 'Pale pink' if ph < 10 else 'Pink'))
