from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

ExperimentId = Literal['pendulum', 'indicator', 'neuron']

class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)

class PendulumParams(StrictModel):
    length: float = Field(default=1.5, ge=0.3, le=3)
    mass: float = Field(default=1, ge=0.1, le=5)
    gravity: float = Field(default=9.81, ge=1, le=25)
    angle: float = Field(default=35, ge=-85, le=85)
    damping: float = Field(default=0.025, ge=0, le=0.5)
    initialVelocity: float = Field(default=0, ge=-2, le=2)

class Addition(StrictModel):
    reagent: Literal['acid', 'base']
    volume: float = Field(ge=0.01, le=50)
    concentration: float = Field(ge=0.0001, le=0.01)

class IndicatorParams(StrictModel):
    initialVolume: float = Field(default=25, ge=10, le=100)
    initialConcentration: float = Field(default=0.01, ge=0.0001, le=0.01)
    additions: list[Addition] = Field(default_factory=list, max_length=200)

    @model_validator(mode='after')
    def capacity(self):
        if self.initialVolume + sum(a.volume for a in self.additions) > 250:
            raise ValueError('Beaker capacity is 250 mL. Reset or reduce additions.')
        return self

class NeuronParams(StrictModel):
    stimulus: float = Field(default=1.8, ge=0, le=3)
    myelinated: bool = True
    paired: bool = False
    interval: float = Field(default=8, ge=2, le=45)
    stimulusDuration: float = Field(default=2, ge=0.25, le=5)
    stimulusPosition: int = Field(default=0, ge=0, le=21, strict=True)

    @model_validator(mode='after')
    def separate_pulses(self):
        if self.paired and self.interval < self.stimulusDuration:
            raise ValueError('Pulse spacing must be at least the stimulus duration.')
        return self

PARAMETERS = {'pendulum': PendulumParams, 'indicator': IndicatorParams, 'neuron': NeuronParams}

class RunRequest(StrictModel):
    parameters: dict = Field(default_factory=dict)

class Point(StrictModel):
    t: float
    value: float
    secondary: float
    kinetic: float | None = None
    potential: float | None = None
    energy: float | None = None
    comparison: float | None = None
    state: list[float] | None = None
    recoveryState: list[float] | None = None
    hydrogen: float | None = None
    hydroxide: float | None = None
    volume: float | None = None
    fraction: float | None = None
    acidMmol: float | None = None
    baseMmol: float | None = None

class Simulation(StrictModel):
    experiment: ExperimentId
    parameters: dict
    series: list[Point]
    summary: dict[str, float | str | bool | None]
    engine: str

class Mapping(StrictModel):
    subject: str = Field(max_length=100)
    components: list[Annotated[str, Field(max_length=150)]] = Field(max_length=20)
    experimentId: ExperimentId | None
    confidence: float = Field(ge=0, le=1)
    uncertainty: str = Field(max_length=1000)
    parameters: dict = Field(default_factory=dict)

class DiagramResponse(StrictModel):
    supported: bool
    provider: str
    mapping: Mapping
    storage: Literal['not-stored', 's3']

class VoiceRequest(StrictModel):
    experiment: ExperimentId
    parameters: dict
    question: str = Field(default='Explain the result', max_length=500)
    time: float = Field(default=0, ge=0, le=250)
    probe: int | None = Field(default=None,ge=0,le=23,strict=True)

class VoiceResponse(StrictModel):
    text: str
    provider: Literal['elevenlabs', 'text-only']
    audio: str | None = None
    note: str | None = None
    guide: Literal['local', 'bedrock'] = 'local'
