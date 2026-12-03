import logging

from django.db import transaction
from django.utils import timezone

from apps.claims.models import Claim, Payout
from apps.claims.services import transition

from .gateways import PermanentGatewayError, get_gateway

logger = logging.getLogger(__name__)


def finalize_payout(payout_id, success, *, transaction_id='', reason=''):
    """Idempotent: webhooks may be delivered more than once."""
    with transaction.atomic():
        payout = Payout.objects.select_for_update().select_related('claim').get(pk=payout_id)
        if payout.status in ('completed', 'failed'):
            return payout.status
        payout.status = 'completed' if success else 'failed'
        payout.transaction_id = transaction_id or payout.transaction_id
        payout.failure_reason = reason
        payout.completed_at = timezone.now() if success else None
        payout.save()
        if success:
            transition(payout.claim_id, 'settled', notes=f'Payout of Rs {payout.amount:,.0f} completed.')
        else:
            transition(payout.claim_id, 'approved', notes=f'Payout failed: {reason[:200]}')
    return payout.status


def initiate_payout(claim_id):
    with transaction.atomic():
        payout = Payout.objects.select_for_update().select_related('claim__claimant').get(claim_id=claim_id)
        claim = payout.claim
        if payout.status in ('processing', 'completed') or claim.status != 'approved':
            return 'skipped'
        payout.status = 'processing'
        payout.save(update_fields=['status'])
        transition(claim.pk, 'payout_initiated', notes='Payout started.')
    try:
        result = get_gateway().send(payout, claim)
    except PermanentGatewayError as exc:
        return finalize_payout(payout.pk, False, reason=str(exc))
    Payout.objects.filter(pk=payout.pk).update(gateway_reference=result['reference'])
    if result['completed']:
        return finalize_payout(payout.pk, True, transaction_id=result['reference'])
    return 'processing'
