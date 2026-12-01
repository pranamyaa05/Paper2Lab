"""Settings, read from the project's .env file (one level above backend/) and the environment."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]  # paper2lab/


def _load_dotenv(path: Path) -> None:
    """Minimal .env reader so the backend needs no extra dependency. Real env vars win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", ""))
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-flash-lite-latest"))
    gemini_rpm: int = field(default_factory=lambda: max(1, int(os.getenv("GEMINI_RPM", "8") or 8)))
    hf_token: str = field(default_factory=lambda: os.getenv("HF_TOKEN") or os.getenv("HUGGINGFACE_API_KEY", ""))
    trellis_space: str = field(default_factory=lambda: os.getenv("TRELLIS_SPACE", "trellis-community/TRELLIS"))
    aws_s3_bucket: str = field(default_factory=lambda: os.getenv("AWS_S3_BUCKET", ""))
    aws_region: str = field(default_factory=lambda: os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION", "us-east-1"))
    aws_s3_endpoint: str = field(default_factory=lambda: os.getenv("AWS_S3_ENDPOINT_URL", ""))
    aws_s3_prefix: str = field(default_factory=lambda: os.getenv("AWS_S3_PREFIX", "paper2lab/shared-labs"))
    shared_repo_dir: Path = field(default_factory=lambda: ROOT / ".cache" / "shared_s3_repo")
    elevenlabs_api_key: str = field(default_factory=lambda: os.getenv("ELEVENLABS_API_KEY", ""))
    elevenlabs_voice_id: str = field(default_factory=lambda: os.getenv("ELEVENLABS_VOICE_ID", "Xb7hH8MSUJpSbSDYk0k2"))
    elevenlabs_model: str = field(default_factory=lambda: os.getenv("ELEVENLABS_MODEL", "eleven_multilingual_v2"))
    # Model for Indian languages. eleven_v3 spoke Kannada and Telugu correctly in tests; eleven_multilingual_v2 did not.
    elevenlabs_model_indic: str = field(default_factory=lambda: os.getenv("ELEVENLABS_MODEL_INDIC", "eleven_v3"))
    elevenlabs_stt_model: str = field(default_factory=lambda: os.getenv("ELEVENLABS_STT_MODEL", "scribe_v1"))
    cache_dir: Path = field(default_factory=lambda: Path(os.getenv("PAPER2LAB_CACHE_DIR", str(ROOT / ".cache" / "gemini"))))
    registry_path: Path = ROOT / "shared" / "registry.json"
    cors_origins: tuple[str, ...] = ("http://localhost:5173", "http://127.0.0.1:5173")
    blender_executable: Path = field(
        default_factory=lambda: Path(
            os.getenv(
                "BLENDER_PATH",
                r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe"
                if Path(r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe").exists()
                else "blender"
            )
        )
    )
    blender_engine_dir: Path = ROOT / "backend" / "app" / "blender_engine"
    blender_generator_script: Path = ROOT / "backend" / "app" / "blender_engine" / "blender_generator.py"
    blender_postprocess_script: Path = ROOT / "backend" / "app" / "blender_engine" / "postprocess_glb.py"
    blender_segment_script: Path = ROOT / "backend" / "app" / "blender_engine" / "segment_organic_glb.py"
    blender_organic_script: Path = ROOT / "backend" / "app" / "blender_engine" / "organic_builder.py"
    blender_output_dir: Path = ROOT / "public" / "models"


settings = Settings()
