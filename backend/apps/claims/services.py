"""Claim workflow. Every status change goes through transition(): validated, row-locked, audited."""
import logging
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.accounts.models import User

from .models import PHOTO_DOC_TYPES, TRANSITIONS, Claim, ClaimStatusHistory, Payout

logger = logging.getLogger(__name__)

INCIDENTS_BY_LINE = {
    'vehicle_2w': {'accident', 'theft', 'fire', 'natural_disaster', 'vandalism', 'own_damage', 'third_party', 'hit_and_run'},
    'vehicle_4w': {'accident', 'theft', 'fire', 'natural_disaster', 'vandalism', 'own_damage', 'third_party', 'hit_and_run'},
    'vehicle_com': {'accident', 'theft', 'fire', 'natural_disaster', 'cargo_damage', 'third_party', 'overturning'},
    'health': {'hospitalization', 'surgery', 'day_care', 'critical_illness', 'accident_injury', 'maternity', 'dental'},
    'home': {'fire', 'flood', 'earthquake', 'burglary', 'accidental_damage', 'structural_damage', 'public_liability', 'natural_disaster'},
}


def validate_claim_target(user, policy, incident_date, incident_type):
    """The policy must be the caller's own, active, and cover the incident date and type."""
    if policy.user_id != user.pk:
        raise ValidationError({'policy': 'Invalid policy.'})          # same message as "not found": no probing
    errors = {}
    if policy.status != 'active':
        errors['policy'] = 'This policy is not active.'
    if incident_date > timezone.localdate():
        errors['incident_date'] = 'Incident date cannot be in the future.'
    elif not policy.start_date <= incident_date <= policy.end_date:
        errors['incident_date'] = 'Incident date is outside the policy period.'
    if incident_type not in INCIDENTS_BY_LINE.get(policy.insurance_line, set()):
        errors['incident_type'] = f'"{incident_type}" is not covered by a {policy.get_insurance_line_display()} policy.'
    if errors:
        raise ValidationError(errors)


def transition(claim_id, to_status, *, by=None, notes='', **fields):
    with transaction.atomic():
        claim = Claim.objects.select_for_update().get(pk=claim_id)
        if to_status not in TRANSITIONS.get(claim.status, frozenset()):
            raise ValidationError({'status': f'A claim in "{claim.status}" cannot move to "{to_status}".'})
        previous, now = claim.status, timezone.now()
        claim.status = to_status
        for name, value in fields.items():
            setattr(claim, name, value)
        if to_status == 'ai_review':
            claim.submitted_at = claim.submitted_at or now
        if to_status in ('additional_info', 'ai_review'):
            claim.sla_due_at = None
        if to_status == 'human_review' and claim.sla_due_at is None:
            claim.sla_due_at = now + timedelta(hours=settings.REVIEW_SLA_HOURS)
        if to_status in ('approved', 'rejected', 'withdrawn') and claim.resolved_at is None:
            claim.resolved_at = now
        claim.save()
        ClaimStatusHistory.objects.create(claim=claim, from_status=previous, to_status=to_status,
                                          changed_by=by, notes=(notes or '')[:1000])
        transaction.on_commit(lambda: _side_effects(str(claim.pk), to_status))
    return claim


def _side_effects(claim_id, status):
    from apps.notifications.tasks import notify_claim_status
    from apps.storage.tasks import generate_claim_report
    notify_claim_status.delay(claim_id, status)
    if status in ('rejected', 'settled'):
        generate_claim_report.delay(claim_id)


def approve_claim(claim_id, amount, *, by=None, notes='', **fields):
    with transaction.atomic():
        claim = transition(claim_id, 'approved', by=by, notes=notes, approved_amount=amount, **fields)
        Payout.objects.get_or_create(claim=claim, defaults={'amount': amount})
        transaction.on_commit(lambda: _queue_payout(str(claim.pk)))
    return claim


def _queue_payout(claim_id):
    from apps.payments.tasks import initiate_payout_task
    initiate_payout_task.delay(claim_id)


def pick_adjuster(high_risk=False):
    """Least-loaded adjuster; high-risk claims go to senior staff (admin role) when available."""
    def least_loaded(roles):
        return (User.objects.filter(role__in=roles, is_active=True)
                .annotate(open_claims=Count('assigned_claims', filter=Q(assigned_claims__status='human_review')))
                .order_by('open_claims', 'date_joined').first())
    return (least_loaded(['admin']) if high_risk else None) or least_loaded(['adjuster', 'admin'])


def missing_evidence(claim):
    types = set(claim.documents.values_list('doc_type', flat=True))
    if claim.insurance_line == 'health':
        return None if types & {'bills', 'discharge_summary'} else 'Upload a hospital bill or discharge summary.'
    return None if types & PHOTO_DOC_TYPES else 'Upload at least one damage / property photo.'


def submit_claim(claim, user):
    if claim.claimant_id != user.pk:
        raise PermissionDenied('Only the claimant can submit this claim.')
    if claim.status not in ('draft', 'additional_info'):
        raise ValidationError({'status': 'Only draft claims (or claims awaiting information) can be submitted.'})
    problem = missing_evidence(claim)
    if problem:
        raise ValidationError({'documents': problem})
    claim = transition(claim.pk, 'ai_review', by=user, notes='Claim submitted for AI review.')

    def start():
        from apps.ai_engine.tasks import run_claim_pipeline
        run_claim_pipeline.delay(str(claim.pk))
    transaction.on_commit(start)
    return claim


def review_claim(claim, adjuster, *, action, approved_amount=None, notes='', rejection_reason=''):
    if not adjuster.is_claims_staff:
        raise PermissionDenied('Only adjusters can review claims.')
    if claim.status != 'human_review':
        raise ValidationError({'status': 'Only claims in human review can be reviewed.'})
    common = {'assigned_adjuster': adjuster, 'adjuster_notes': notes}
    if action == 'approve':
        if approved_amount > claim.policy.max_payable:
            raise ValidationError({'approved_amount': 'Approved amount exceeds the policy cover.'})
        if claim.claimed_amount and approved_amount > claim.claimed_amount:
            raise ValidationError({'approved_amount': f'Approved amount cannot exceed the amount claimed (Rs {claim.claimed_amount:,.0f}).'})
        estimate = claim.ai_estimated_cost
        if estimate and approved_amount > estimate * Decimal('1.5') and not notes.strip():
            raise ValidationError({'notes': 'The approved amount is more than 50% above the AI estimate. Add a justification in the notes.'})
        return approve_claim(claim.pk, approved_amount, by=adjuster, notes='Approved by adjuster.', **common)   # internal notes stay in adjuster_notes
    if action == 'reject':
        return transition(claim.pk, 'rejected', by=adjuster, notes=rejection_reason,
                          rejection_reason=rejection_reason, **common)
    return transition(claim.pk, 'additional_info', by=adjuster, notes=notes or 'Additional information requested.', **common)


def withdraw_claim(claim, user):
    if claim.claimant_id != user.pk:
        raise PermissionDenied('Only the claimant can withdraw this claim.')
    return transition(claim.pk, 'withdrawn', by=user, notes='Withdrawn by claimant.')
