from celery import shared_task

from . import services
from .gateways import GatewayError


@shared_task(bind=True, max_retries=5)
def initiate_payout_task(self, claim_id):
    try:
        return services.initiate_payout(claim_id)
    except GatewayError as exc:
        # transient failure: put the payout back so the retry can start it again
        from apps.claims.models import Claim, Payout
        from apps.claims.services import transition
        Payout.objects.filter(claim_id=claim_id, status='processing').update(status='pending')
        if Claim.objects.filter(pk=claim_id, status='payout_initiated').exists():
            transition(claim_id, 'approved', notes='Payout gateway unavailable; will retry.')
        raise self.retry(exc=exc, countdown=min(900, 30 * 2 ** self.request.retries))
