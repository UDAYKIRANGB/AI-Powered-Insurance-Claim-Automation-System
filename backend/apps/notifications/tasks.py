import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

logger = logging.getLogger(__name__)

MESSAGES = {
    'ai_review': ('Claim received', 'Your claim {n} was received and is being analysed.'),
    'human_review': ('Claim under review', 'Your claim {n} is now with an adjuster.'),
    'additional_info': ('More information needed', 'Your claim {n} needs more information. Please open it and add the requested details.'),
    'approved': ('Claim approved', 'Good news - claim {n} was approved for Rs {amount}.'),
    'rejected': ('Claim decision', 'Claim {n} could not be approved. Reason: {reason}'),
    'payout_initiated': ('Payout started', 'The payout of Rs {amount} for claim {n} has started.'),
    'settled': ('Claim settled', 'Rs {amount} for claim {n} has been paid out.'),
    'withdrawn': ('Claim withdrawn', 'Claim {n} was withdrawn.'),
}


def notify(user, claim, kind, title, body, email=True):
    from .models import Notification
    Notification.objects.create(user=user, claim=claim, kind=kind, title=title, body=body)
    if email and user.email:
        try:
            send_mail(f'InsureAI: {title}', body, settings.DEFAULT_FROM_EMAIL, [user.email])
        except Exception:                                    # a mail outage must never fail the workflow
            logger.exception('Email to %s failed', user.email)


@shared_task
def notify_claim_status(claim_id, status):
    from apps.claims.models import Claim
    claim = Claim.objects.select_related('claimant').filter(pk=claim_id).first()
    if not claim or status not in MESSAGES:
        return
    title, template = MESSAGES[status]
    notify(claim.claimant, claim, f'claim_{status}', title,
           template.format(n=claim.claim_number, amount=f'{claim.approved_amount or 0:,.0f}', reason=claim.rejection_reason or 'see claim details'))


@shared_task
def notify_user_assigned(user_id, claim_id):
    from apps.accounts.models import User
    from apps.claims.models import Claim
    user, claim = User.objects.filter(pk=user_id).first(), Claim.objects.filter(pk=claim_id).first()
    if user and claim:
        notify(user, claim, 'claim_assigned', 'Claim assigned to you',
               f'{claim.claim_number} ({claim.ai_fraud_risk or "n/a"} fraud risk) is waiting for review.', email=False)


@shared_task
def send_renewal_reminders():
    from apps.accounts.models import Policy
    from .models import Notification
    sent, today = 0, timezone.localdate()
    for days in (30, 15, 7, 1):
        for policy in Policy.objects.filter(status='active', end_date=today + timedelta(days=days)).select_related('user'):
            kind = f'renewal_{policy.policy_number}_{days}d'
            if not Notification.objects.filter(user=policy.user, kind=kind).exists():
                notify(policy.user, None, kind, 'Policy renewal reminder',
                       f'Policy {policy.policy_number} expires in {days} day(s) on {policy.end_date:%d %b %Y}.')
                sent += 1
    return sent
