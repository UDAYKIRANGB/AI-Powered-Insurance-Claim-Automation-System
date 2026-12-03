"""Claim processing pipeline: OCR -> vision -> cost -> fraud (incl. duplicate photos & document cross-checks) -> routing."""
import logging
import re
from datetime import datetime, timedelta
from decimal import Decimal

from django.conf import settings
from django.utils import timezone

from apps.claims.files import local_paths
from apps.claims.models import PHOTO_DOC_TYPES, Claim, ClaimDocument
from apps.claims.services import approve_claim, pick_adjuster, transition
from apps.notifications.tasks import notify_user_assigned

from .imaging import hamming
from .services import analyze_damage, detect_fraud, estimate_cost

logger = logging.getLogger(__name__)
NEVER_AUTO_APPROVE = {'theft', 'fire', 'burglary', 'hit_and_run', 'overturning', 'critical_illness'}


def _parse_date(text):
    for fmt in ('%d/%m/%Y', '%d-%m-%Y', '%d.%m.%Y', '%d/%m/%y'):
        try:
            return datetime.strptime(str(text).strip(), fmt).date()
        except ValueError:
            continue
    return None


def find_duplicate_photos(claim, photos):
    """Claim numbers of other claims that used the same (or near-identical) photo."""
    sums = [d.checksum_sha256 for d in photos if d.checksum_sha256]
    hashes = [d.image_hash for d in photos if d.image_hash]
    found = set(ClaimDocument.objects.filter(checksum_sha256__in=sums).exclude(claim=claim)
                .values_list('claim__claim_number', flat=True)[:5]) if sums else set()
    if hashes:
        recent = (ClaimDocument.objects.filter(doc_type__in=PHOTO_DOC_TYPES).exclude(claim=claim).exclude(image_hash='')
                  .order_by('-uploaded_at').values_list('image_hash', 'claim__claim_number')[:5000])
        found |= {number for h, number in recent if any(hamming(h, mine) <= 5 for mine in hashes)}
    return sorted(found)


STOPWORDS = {'with', 'from', 'this', 'that', 'have', 'after', 'patient', 'person', 'acute', 'chronic', 'severe', 'mild', 'disease',
             'syndrome', 'case', 'diagnosis', 'hospital', 'admitted', 'treatment', 'pain', 'problem', 'been', 'were', 'also', 'very', 'suffered'}


def _words(text):
    return {w for w in re.findall(r'[a-z]{4,}', (text or '').lower()) if w not in STOPWORDS}


def _related(a, b):
    return a[:5] == b[:5]          # appendix ~ appendicitis


def cross_check_documents(claim, docs):
    """Compare what the OCR read from documents with what the claimant typed."""
    flags, score = [], 0
    for d in docs:
        data = (d.ai_analysis or {}).get('extracted') or {}
        if d.doc_type in ('bills', 'repair_estimate') and data.get('total_amount') and claim.claimed_amount:
            total = Decimal(str(data['total_amount']))
            if total > 0 and claim.claimed_amount > total * Decimal('1.10'):
                flags.append(f'Claimed amount is {round((claim.claimed_amount / total - 1) * 100)}% above the {d.get_doc_type_display().lower()} total')
                score += 25
        if d.doc_type == 'police_report' and data.get('incident_date'):
            fir_date = _parse_date(data['incident_date'])
            if fir_date and abs((fir_date - claim.incident_date).days) > 1:
                flags.append('FIR date does not match the incident date'); score += 20
        if d.doc_type == 'rc_copy' and data.get('registration_number') and claim.policy.vehicle:
            if data['registration_number'].replace(' ', '').upper() != claim.policy.vehicle.registration_number:
                flags.append('RC registration number does not match the insured vehicle'); score += 30
    if claim.insurance_line == 'health':          # does what the claimant wrote match the diagnosis on the bill / discharge summary?
        described = _words(claim.incident_description)
        for d in docs:
            if d.doc_type not in ('bills', 'discharge_summary'):
                continue
            diagnosis = ((d.ai_analysis or {}).get('extracted') or {}).get('diagnosis')
            wanted = _words(diagnosis)
            if wanted and described and not any(_related(a, b) for a in wanted for b in described):
                flags.append(f'Claim description does not match the diagnosis on the {d.get_doc_type_display().lower()} ("{diagnosis[:40]}")')
                score += 20
                break
    return flags, score


def build_claim_data(claim):
    policy, vehicle, prop = claim.policy, claim.policy.vehicle, claim.policy.property
    return {
        'insurance_line': claim.insurance_line, 'incident_type': claim.incident_type,
        'incident_description': claim.incident_description, 'incident_date': str(claim.incident_date),
        'incident_time': str(claim.incident_time or ''), 'police_report_number': claim.police_report_number,
        'claimed_amount': float(claim.claimed_amount or 0), 'cover': float(policy.max_payable),
        'idv': float(policy.idv or 0), 'sum_insured': float(policy.sum_insured), 'policy_start_date': str(policy.start_date),
        'admission_date': str(claim.admission_date or ''), 'discharge_date': str(claim.discharge_date or ''),
        'built_year': prop.built_year if prop else None,
        'vehicle_year': vehicle.year if vehicle else None, 'engine_cc': vehicle.engine_cc if vehicle else None,
    }


def run_pipeline(claim_id):
    claim = Claim.objects.select_related('policy__vehicle', 'policy__property', 'claimant').get(pk=claim_id)
    if claim.status != 'ai_review':                       # idempotent: retries / duplicate deliveries are no-ops
        return {'skipped': claim.status}

    from apps.ocr.services import process_claim_documents
    process_claim_documents(claim_id)                     # only documents not already read on upload
    claim.refresh_from_db()
    docs = list(claim.documents.all())
    photos = [d for d in docs if d.doc_type in PHOTO_DOC_TYPES]

    data = build_claim_data(claim)
    with local_paths(photos) as paths:
        ai = analyze_damage(paths, data)
    severity, parts = ai.get('severity', 'moderate'), ai.get('damaged_parts') or []
    estimate = estimate_cost(parts, severity, data)

    recent = claim.claimant.claims.filter(created_at__gte=timezone.now() - timedelta(days=365)).exclude(pk=claim.pk).count()
    flags, score = detect_fraud(data, recent)
    extra_flags, extra_score = cross_check_documents(claim, docs)
    flags, score = flags + extra_flags, score + extra_score
    duplicates = find_duplicate_photos(claim, photos)
    if duplicates:
        flags.append('Photo matches an image used in claim ' + ', '.join(duplicates[:3])); score += 30
    relevant = ai.get('is_relevant')
    if relevant is False:
        flags.append('Photos do not appear to show the claimed damage: ' + str(ai.get('relevance_reason', ''))[:120]); score += 25
        severity, parts, estimate = '', [], None             # the photo is not evidence of damage: no severity, items or estimate
        ai['confidence_score'] = 0.0
    if relevant is not False and photos and any(d.file_size < 60 * 1024 for d in photos):
        ai['confidence_score'] = max(0.4, float(ai.get('confidence_score', 0.6)) - 0.1)
    score = min(100, score)
    risk = 'high' if score >= settings.AI_HIGH_FRAUD_SCORE else 'medium' if score >= settings.AI_MEDIUM_FRAUD_SCORE else 'low'
    confidence = float(ai.get('confidence_score', 0.6))

    claimed = claim.claimed_amount or estimate
    payable = max(Decimal('0'), min(estimate or Decimal('0'), claimed or Decimal('0'), claim.policy.max_payable) - claim.policy.deductible)
    auto = (risk == 'low' and severity == 'minor' and relevant is not False and payable > 0
            and estimate <= settings.AI_AUTO_APPROVE_MAX_AMOUNT and confidence >= settings.AI_AUTO_APPROVE_MIN_CONFIDENCE
            and claim.incident_type not in NEVER_AUTO_APPROVE)
    fields = dict(ai_severity=severity, ai_confidence_score=confidence, ai_estimated_cost=estimate, ai_damaged_parts=parts,
                  ai_fraud_risk=risk, ai_fraud_score=score, ai_fraud_flags=flags, ai_relevance_ok=relevant,
                  ai_processed_at=timezone.now(),
                  ai_analysis_raw={'damage': ai, 'estimate': float(estimate) if estimate is not None else None, 'fraud_score': score, 'duplicates': duplicates})
    summary = (('Photos do not show the claimed damage, so no severity or estimate was produced; ' if relevant is False else
                f'Severity {severity}, confidence {confidence:.0%}, estimate Rs {estimate:,.0f} vs claimed Rs {claimed:,.0f}; ')
               + f'fraud risk {risk} ({score}/100).')
    if auto:
        fields['ai_analysis_raw']['summary'] = summary          # staff-only detail; the claimant-visible history stays neutral
        approve_claim(claim_id, payable, notes='Approved automatically after review.', **fields)
        return {'status': 'approved', 'amount': float(payable)}
    adjuster = pick_adjuster(high_risk=risk == 'high')
    fields['ai_analysis_raw']['summary'] = summary + (' Escalated to senior adjuster.' if risk == 'high' else '')
    transition(claim_id, 'human_review', notes='Sent to an adjuster for review.',
               assigned_adjuster=adjuster, **fields)
    if adjuster:
        notify_user_assigned.delay(str(adjuster.pk), claim_id)
    return {'status': 'human_review', 'risk': risk}
