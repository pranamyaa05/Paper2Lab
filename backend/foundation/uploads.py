import io
import subprocess
import sys
from dataclasses import dataclass
from threading import BoundedSemaphore
from PIL import Image, ImageOps, UnidentifiedImageError
from .config import ROOT, Settings
from .errors import PipelineError

PDF_SLOTS = BoundedSemaphore(2)


@dataclass(frozen=True)
class ValidatedUpload:
    media_type: str
    extension: str
    preview: bytes
    width: int
    height: int
    pages: int


def validate_upload(data: bytes, claimed_type: str | None, settings: Settings) -> ValidatedUpload:
    if not data or len(data) > settings.max_upload_bytes:
        raise PipelineError('UPLOAD_SIZE', 'Upload must be nonempty and no larger than 8 MiB.', status=413)
    detected = 'application/pdf' if data.startswith(b'%PDF-') else 'image/png' if data.startswith(b'\x89PNG\r\n\x1a\n') else 'image/jpeg' if data.startswith(b'\xff\xd8\xff') else None
    if detected is None or claimed_type != detected:
        raise PipelineError('UPLOAD_TYPE', 'Content type and file signature must agree: PNG, JPEG or PDF.', status=415)
    pages = 1
    source = data
    if detected == 'application/pdf':
        if not PDF_SLOTS.acquire(blocking=False):
            raise PipelineError('PDF_CAPACITY', 'PDF preview capacity is busy. Retry later.', True, 429)
        try:
            result = subprocess.run([sys.executable, '-m', 'backend.foundation.pdf_preview'], input=data,
                capture_output=True, timeout=15, cwd=ROOT)
            if result.returncode != 0:
                raise PipelineError('INVALID_PDF', 'PDF is malformed, password-protected, empty or exceeds the 20-page limit.')
            header, source = result.stdout.split(b'\n', 1)
            pages = int(header)
            if pages > settings.max_pdf_pages:
                raise PipelineError('PDF_PAGE_LIMIT', 'PDF exceeds the configured page limit.')
        except subprocess.TimeoutExpired as error:
            raise PipelineError('PDF_TIMEOUT', 'PDF preview exceeded its 15-second processing limit.') from error
        finally:
            PDF_SLOTS.release()
    try:
        with Image.open(io.BytesIO(source)) as image:
            if image.width > settings.max_image_dimension or image.height > settings.max_image_dimension:
                raise PipelineError('IMAGE_DIMENSIONS', 'Image dimensions must be at most 4096 by 4096 pixels.')
            image.load()
            normalized = ImageOps.exif_transpose(image).convert('RGB')
            normalized.thumbnail((1536, 1536))
            preview = io.BytesIO()
            normalized.save(preview, format='PNG')
            return ValidatedUpload(detected, {'image/png':'png', 'image/jpeg':'jpg', 'application/pdf':'pdf'}[detected], preview.getvalue(), *normalized.size, pages)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise PipelineError('INVALID_IMAGE', 'The file could not be decoded as a valid image.') from error
