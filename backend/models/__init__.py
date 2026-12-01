"""Independent deterministic engines; compatibility imports for the existing API."""
from .pendulum import pendulum
from .chemistry import indicator, ph_from_excess
from .neuron import neuron, REST

ENGINES = {"pendulum": pendulum, "indicator": indicator, "neuron": neuron}
