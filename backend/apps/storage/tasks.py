import io
import logging

from celery import shared_task
from django.core.files.base import ContentFile

from . import services

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3)
def offload_photo_to_cloudinary(self, document_id):
    """Push a claim photo to the Cloudinary CDN (if configured) and keep the URLs on the document."""
    from apps.claims.files import local_path
    from apps.claims.models import ClaimDocument
    if not services.cloudinary_configured():
        return 'skipped'
    doc = ClaimDocument.objects.filter(pk=document_id).first()
    if not doc or (doc.storage_metadata or {}).get('backend') == 'cloudinary':
        return 'skipped'
    try:
        with local_path(doc.file) as path:
            doc.storage_metadata = services.upload_photo(path, doc.claim_id, doc.file_name)
        doc.save(update_fields=['storage_metadata'])
    except Exception as exc:
        raise self.retry(exc=exc, countdown=30 * 2 ** self.request.retries)
    return 'uploaded'


@shared_task
def generate_claim_report(claim_id):
    """PDF decision report, saved through the default storage (S3 in production)."""
    from apps.claims.models import Claim
    claim = Claim.objects.select_related('claimant').filter(pk=claim_id).first()
    if not claim:
        return None
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table
    except ImportError:
        logger.warning('reportlab not installed; skipping report for %s', claim.claim_number)
        return None
    buffer, styles = io.BytesIO(), getSampleStyleSheet()
    rows = [['Claim', claim.claim_number], ['Claimant', claim.claimant.get_full_name() or claim.claimant.email],
            ['Line', claim.insurance_line], ['Incident', f'{claim.incident_type} on {claim.incident_date}'],
            ['Status', claim.status], ['Claimed', f'Rs {claim.claimed_amount or 0:,.0f}'],
            ['Approved', f'Rs {claim.approved_amount or 0:,.0f}'], ['Decision note', claim.rejection_reason or '-']]
    SimpleDocTemplate(buffer, pagesize=A4).build([Paragraph('InsureAI - Claim Decision Report', styles['Title']),
                                                  Spacer(1, 12), Table(rows, colWidths=[120, 360])])
    claim.report_file.save(f'{claim.claim_number}.pdf', ContentFile(buffer.getvalue()), save=False)
    claim.save(update_fields=['report_file'])
    return claim.report_file.name
