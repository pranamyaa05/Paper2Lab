"""Compatibility contract shared with the frontend; bump when either side changes."""
import json
from pathlib import Path

CONTRACT = json.loads((Path(__file__).resolve().parents[1] / 'shared' / 'backend-contract.json').read_text())
SCHEMA_VERSION = CONTRACT['schemaVersion']
MODEL_VERSION = CONTRACT['modelVersion']
