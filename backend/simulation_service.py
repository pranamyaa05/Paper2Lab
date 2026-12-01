"""Small bounded cache; callers never modify cached deterministic trajectories."""
import json
from functools import lru_cache
from .schemas import PARAMETERS
from .models import ENGINES

@lru_cache(maxsize=12)
def _run(experiment_id: str, serialized: str) -> dict:
    return ENGINES[experiment_id](PARAMETERS[experiment_id].model_validate_json(serialized))

def run_simulation(experiment_id: str, parameters) -> dict:
    return _run(experiment_id, json.dumps(parameters.model_dump(), sort_keys=True))
