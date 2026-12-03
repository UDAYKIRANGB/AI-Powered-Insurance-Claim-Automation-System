from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from .models import Claim
from .services import transition


@shared_task
def expire_stale_drafts(days=30):
    """Withdraw drafts that were never submitted."""
    cutoff = timezone.now() - timedelta(days=days)
    ids = list(Claim.objects.filter(status='draft', created_at__lt=cutoff).values_list('pk', flat=True))
    for claim_id in ids:
        transition(claim_id, 'withdrawn', notes='Draft expired after 30 days without submission.')
    return len(ids)
