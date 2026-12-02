import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Tests never touch the shared cache, TRELLIS or Blender unless a test opts in with monkeypatch.
os.environ.setdefault("SHARED_CACHE", "0")
os.environ.setdefault("AUTO_TRELLIS", "0")
os.environ.setdefault("BLENDER_POSTPROCESS", "0")
