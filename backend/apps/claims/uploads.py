"""Server-side upload validation: size, extension, real content (magic bytes), decodable image."""
import hashlib
from pathlib import Path

from django.conf import settings
from PIL import Image, UnidentifiedImageError
from rest_framework.exceptions import ValidationError

from .models import PHOTO_DOC_TYPES

SIGNATURES = [(b'%PDF-', 'application/pdf'), (b'\xff\xd8\xff', 'image/jpeg'), (b'\x89PNG\r\n\x1a\n', 'image/png')]


def sniff_mime(head):
    for signature, mime in SIGNATURES:
        if head.startswith(signature):
            return mime
    if head[:4] == b'RIFF' and head[8:12] == b'WEBP':
        return 'image/webp'
    return None


def validate_upload(f, doc_type):
    if f.size > settings.MAX_UPLOAD_BYTES:
        raise ValidationError({'file': f'File is larger than {settings.MAX_UPLOAD_BYTES // (1024 * 1024)} MB.'})
    if Path(f.name).suffix.lower() not in settings.ALLOWED_UPLOAD_EXTENSIONS:
        raise ValidationError({'file': 'Only JPG, PNG, WEBP or PDF files are allowed.'})
    head = f.read(16)
    f.seek(0)
    mime = sniff_mime(head)
    if not mime:
        raise ValidationError({'file': 'File content is not a valid JPG, PNG, WEBP or PDF.'})
    if doc_type in PHOTO_DOC_TYPES and mime == 'application/pdf':
        raise ValidationError({'file': 'Damage / property photos must be images, not PDF.'})
    if mime.startswith('image/'):
        try:
            with Image.open(f) as img:
                img.verify()
        except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError):
            raise ValidationError({'file': 'The image is corrupted or cannot be read.'})
        finally:
            f.seek(0)
    return mime


def sha256_of(f):
    digest = hashlib.sha256()
    for chunk in f.chunks():
        digest.update(chunk)
    f.seek(0)
    return digest.hexdigest()
