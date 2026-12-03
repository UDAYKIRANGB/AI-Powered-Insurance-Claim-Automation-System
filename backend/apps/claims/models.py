import uuid
from pathlib import Path

from django.db import models
from django.db.models import Q
from django.utils import timezone

PHOTO_DOC_TYPES = frozenset({'damage_photo', 'property_photo'})
OPEN_STATUSES = ('ai_review', 'human_review', 'additional_info')

# Allowed status changes. Everything goes through claims.services.transition().
TRANSITIONS = {
    'draft': frozenset({'ai_review', 'withdrawn'}),
    'ai_review': frozenset({'approved', 'human_review', 'withdrawn'}),
    'human_review': frozenset({'approved', 'rejected', 'additional_info', 'withdrawn'}),
    'additional_info': frozenset({'ai_review', 'human_review', 'withdrawn'}),
    'approved': frozenset({'payout_initiated', 'settled'}),
    'payout_initiated': frozenset({'settled', 'approved'}),
    'rejected': frozenset(), 'settled': frozenset(), 'withdrawn': frozenset(),
}


def claim_upload_path(instance, filename):
    # server-generated name: no user-controlled path components
    return f'claims/{instance.claim_id}/{uuid.uuid4().hex}{Path(filename).suffix.lower()}'


def report_upload_path(instance, filename):
    return f'reports/{instance.pk}/{filename}'


class Claim(models.Model):
    STATUS_CHOICES = [(s, s.replace('_', ' ').title()) for s in TRANSITIONS]
    INCIDENT_TYPES = [(t, t.replace('_', ' ').title()) for t in (
        'accident', 'theft', 'fire', 'natural_disaster', 'vandalism', 'own_damage', 'third_party', 'hit_and_run',
        'cargo_damage', 'overturning', 'hospitalization', 'surgery', 'day_care', 'critical_illness',
        'accident_injury', 'maternity', 'dental', 'flood', 'earthquake', 'burglary', 'accidental_damage',
        'structural_damage', 'public_liability')]
    SEVERITY = [('minor', 'Minor'), ('moderate', 'Moderate'), ('severe', 'Severe'), ('total_loss', 'Total loss')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    claim_number = models.CharField(max_length=30, unique=True, blank=True)
    policy = models.ForeignKey('accounts.Policy', on_delete=models.PROTECT, related_name='claims')
    claimant = models.ForeignKey('accounts.User', on_delete=models.PROTECT, related_name='claims')
    assigned_adjuster = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True,
                                          related_name='assigned_claims')
    insurance_line = models.CharField(max_length=20, blank=True)

    incident_type = models.CharField(max_length=30, choices=INCIDENT_TYPES)
    incident_date = models.DateField()
    incident_time = models.TimeField(null=True, blank=True)
    incident_location = models.TextField()
    incident_description = models.TextField()
    police_report_number = models.CharField(max_length=50, blank=True)
    witness_details = models.TextField(blank=True)
    patient_name = models.CharField(max_length=200, blank=True)
    hospital_name = models.CharField(max_length=200, blank=True)
    admission_date = models.DateField(null=True, blank=True)
    discharge_date = models.DateField(null=True, blank=True)
    diagnosis = models.TextField(blank=True)
    pre_authorization_number = models.CharField(max_length=50, blank=True)

    claimed_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    approved_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    rejection_reason = models.TextField(blank=True)
    adjuster_notes = models.TextField(blank=True)

    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default='draft')
    ai_severity = models.CharField(max_length=20, choices=SEVERITY, blank=True)
    ai_confidence_score = models.FloatField(null=True, blank=True)
    ai_estimated_cost = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    ai_damaged_parts = models.JSONField(default=list, blank=True)
    ai_fraud_risk = models.CharField(max_length=20, blank=True, db_index=True)
    ai_fraud_score = models.PositiveSmallIntegerField(null=True, blank=True)
    ai_fraud_flags = models.JSONField(default=list, blank=True)
    ai_relevance_ok = models.BooleanField(null=True, blank=True)
    ai_analysis_raw = models.JSONField(default=dict, blank=True)
    ai_processed_at = models.DateTimeField(null=True, blank=True)

    payout_account_holder = models.CharField(max_length=120, blank=True)
    payout_account_number = models.CharField(max_length=20, blank=True)
    payout_ifsc = models.CharField(max_length=11, blank=True)
    report_file = models.FileField(upload_to=report_upload_path, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    sla_due_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'claims'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', '-created_at'], name='claim_status_created_idx'),
            models.Index(fields=['insurance_line', 'status'], name='claim_line_status_idx'),
            models.Index(fields=['claimant', 'status'], name='claim_user_status_idx'),
            models.Index(fields=['assigned_adjuster', 'status'], name='claim_adj_status_idx'),
            models.Index(fields=['status', 'sla_due_at'], name='claim_sla_idx'),
        ]
        constraints = [models.CheckConstraint(
            check=Q(claimed_amount__isnull=True) | Q(claimed_amount__gte=0), name='claim_amount_non_negative')]

    def save(self, *args, **kwargs):
        if not self.insurance_line and self.policy_id:
            self.insurance_line = self.policy.insurance_line
        if not self.claim_number:
            code = (self.insurance_line or 'gen').split('_')[-1].upper()[:6]
            self.claim_number = f'CLM-{code}-{timezone.now():%y%m%d}-{uuid.uuid4().hex[:6].upper()}'
        super().save(*args, **kwargs)

    @property
    def payout_account_last4(self):
        return self.payout_account_number[-4:] if self.payout_account_number else ''

    def __str__(self):
        return self.claim_number


class ClaimDocument(models.Model):
    DOC_TYPES = [(t, t.replace('_', ' ').title()) for t in (
        'damage_photo', 'property_photo', 'rc_copy', 'dl_copy', 'police_report', 'repair_estimate',
        'discharge_summary', 'bills', 'prescription', 'lab_report', 'pre_auth', 'fire_report',
        'ownership_proof', 'surveyor_report', 'other')]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    claim = models.ForeignKey(Claim, on_delete=models.CASCADE, related_name='documents')
    doc_type = models.CharField(max_length=30, choices=DOC_TYPES)
    file = models.FileField(upload_to=claim_upload_path)
    file_name = models.CharField(max_length=255)
    file_size = models.PositiveIntegerField()
    mime_type = models.CharField(max_length=100)
    checksum_sha256 = models.CharField(max_length=64, db_index=True, blank=True)
    image_hash = models.CharField(max_length=16, blank=True, db_index=True)      # perceptual hash (dHash)
    is_ai_analyzed = models.BooleanField(default=False)
    ai_analysis = models.JSONField(default=dict, blank=True)
    storage_metadata = models.JSONField(default=dict, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'claim_documents'
        indexes = [models.Index(fields=['claim', 'doc_type'], name='doc_claim_type_idx')]


class ClaimStatusHistory(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    claim = models.ForeignKey(Claim, on_delete=models.CASCADE, related_name='status_history')
    from_status = models.CharField(max_length=30, blank=True)
    to_status = models.CharField(max_length=30)
    changed_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, blank=True)
    notes = models.TextField(blank=True)
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'claim_status_history'
        ordering = ['changed_at']
        indexes = [models.Index(fields=['to_status', 'changed_at'], name='hist_status_time_idx')]


class Payout(models.Model):
    STATUS = [('pending', 'Pending'), ('processing', 'Processing'), ('completed', 'Completed'), ('failed', 'Failed')]
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    claim = models.OneToOneField(Claim, on_delete=models.PROTECT, related_name='payout')
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=20, choices=STATUS, default='pending')
    idempotency_key = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    gateway_reference = models.CharField(max_length=100, blank=True, db_index=True)
    transaction_id = models.CharField(max_length=100, blank=True)
    failure_reason = models.TextField(blank=True)
    initiated_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'payouts'
