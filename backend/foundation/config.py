import os
from functools import lru_cache
from pathlib import Path
from typing import Literal
from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, SecretStr, model_validator

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseModel):
    model_config = ConfigDict(frozen=True)
    environment: Literal['development', 'test', 'production'] = 'development'
    database_url: str = f'sqlite+pysqlite:///{(ROOT / ".local/paper2lab.db").as_posix()}'
    storage_backend: Literal['local', 's3'] = 'local'
    storage_root: Path = ROOT / '.local/private-uploads'
    s3_bucket: str = ''
    region: str = 'us-east-1'
    bedrock_model_id: str = ''
    bedrock_image_input_enabled: bool = False
    upload_key: SecretStr = SecretStr('')
    max_upload_bytes: int = 8 * 1024 * 1024
    max_image_dimension: int = 4096
    max_pdf_pages: int = 20
    rate_per_minute: int = 20

    @model_validator(mode='after')
    def deployment_constraints(self):
        target = self.storage_root.resolve()
        if any(target.is_relative_to(ROOT / path) for path in ['public', 'dist', 'src']):
            raise ValueError('Private uploads must be outside frontend asset directories.')
        if self.storage_backend == 's3' and not self.s3_bucket:
            raise ValueError('S3 storage requires S3_BUCKET.')
        if self.environment == 'production':
            if not self.database_url.startswith('postgresql+psycopg://'):
                raise ValueError('Production requires PostgreSQL through psycopg.')
            if len(self.upload_key.get_secret_value()) < 32:
                raise ValueError('Production requires an operator UPLOAD_API_KEY of at least 32 characters.')
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    load_dotenv(ROOT / '.env')
    overrides = dict(
        environment=os.getenv('APP_ENV', 'development'),
        storage_backend=os.getenv('STORAGE_BACKEND', 'local'),
        storage_root=Path(os.getenv('STORAGE_ROOT') or ROOT / '.local/private-uploads'),
        s3_bucket=os.getenv('S3_BUCKET', ''), region=os.getenv('AWS_REGION', 'us-east-1'),
        bedrock_model_id=os.getenv('BEDROCK_MODEL_ID', ''),
        bedrock_image_input_enabled=os.getenv('BEDROCK_IMAGE_INPUT_ENABLED', 'false').lower() == 'true',
        upload_key=os.getenv('UPLOAD_API_KEY', ''),
    )
    if os.getenv('DATABASE_URL'):
        overrides['database_url'] = os.environ['DATABASE_URL']
    return Settings(**overrides)
