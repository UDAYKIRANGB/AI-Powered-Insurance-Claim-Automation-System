from celery import shared_task


@shared_task(bind=True, max_retries=2, default_retry_delay=30)
def process_uploaded_document(self, document_id):
    """Runs right after upload. Tasks take an ID, never a temp-file path (which may not exist on the worker)."""
    from apps.claims.models import PHOTO_DOC_TYPES, ClaimDocument
    from .services import process_document_record
    doc = ClaimDocument.objects.select_related('claim').filter(pk=document_id).first()
    if not doc:
        return None
    if doc.doc_type in PHOTO_DOC_TYPES:
        from apps.storage.tasks import offload_photo_to_cloudinary
        offload_photo_to_cloudinary.delay(document_id)
        return 'photo'
    try:
        return process_document_record(doc)
    except Exception as exc:
        raise self.retry(exc=exc)
