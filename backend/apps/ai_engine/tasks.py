import logging
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3)
def run_claim_pipeline(self, claim_id):
    from apps.claims.models import Claim
    from apps.claims.services import transition

    from .pipeline import run_pipeline
    try:
        return run_pipeline(claim_id)
    except Exception as exc:
        logger.exception('AI pipeline failed for claim %s', claim_id)
        if self.request.retries >= self.max_retries:       # never leave a claim stuck: hand it to a human
            if Claim.objects.filter(pk=claim_id, status='ai_review').exists():
                transition(claim_id, 'human_review', notes='Sent to an adjuster for review.')   # details are in the logs, not shown to the claimant
            return {'status': 'fallback_to_human'}
        raise self.retry(exc=exc, countdown=30 * 2 ** self.request.retries)


@shared_task
def requeue_stuck_claims(minutes=15):
    """Beat task: re-run claims that have sat in ai_review (e.g. worker crashed mid-task)."""
    from apps.claims.models import Claim
    stuck = Claim.objects.filter(status='ai_review', updated_at__lt=timezone.now() - timedelta(minutes=minutes))
    ids = [str(pk) for pk in stuck.values_list('pk', flat=True)]
    for claim_id in ids:
        run_claim_pipeline.delay(claim_id)
    return len(ids)
