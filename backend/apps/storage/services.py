"""Cloudinary (photo CDN: auto-quality, thumbnails). Documents/PDFs live in the default Django storage (S3 in production)."""
import logging
import os

from django.conf import settings

logger = logging.getLogger(__name__)


def cloudinary_configured():
    return bool(settings.CLOUDINARY_CLOUD_NAME and settings.CLOUDINARY_API_KEY and settings.CLOUDINARY_API_SECRET)


def _configure():
    import cloudinary
    cloudinary.config(cloud_name=settings.CLOUDINARY_CLOUD_NAME, api_key=settings.CLOUDINARY_API_KEY,
                      api_secret=settings.CLOUDINARY_API_SECRET, secure=True)


def upload_photo(path, claim_id, filename=''):
    import cloudinary.uploader
    _configure()
    result = cloudinary.uploader.upload(
        path, folder=f'insureai/claims/{claim_id}', resource_type='image', tags=[f'claim_{claim_id}'],
        context={'original_filename': filename or os.path.basename(path)},
        transformation=[{'width': 2400, 'crop': 'limit'}, {'quality': 'auto'}],
        eager=[{'width': 400, 'height': 300, 'crop': 'fill', 'quality': 'auto:low'}], eager_async=True)
    eager = result.get('eager') or [{}]
    return {'backend': 'cloudinary', 'public_id': result['public_id'], 'secure_url': result['secure_url'],
            'thumbnail_url': eager[0].get('secure_url', ''), 'width': result.get('width'), 'height': result.get('height')}


def delete_photo(public_id):
    import cloudinary.uploader
    _configure()
    return cloudinary.uploader.destroy(public_id).get('result') == 'ok'
