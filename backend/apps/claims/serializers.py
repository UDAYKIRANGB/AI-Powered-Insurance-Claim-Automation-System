from decimal import Decimal
import re

from rest_framework import serializers

from apps.accounts.serializers import PolicySerializer, UserProfileSerializer

from .models import Claim, ClaimDocument, ClaimStatusHistory, Payout
from .services import validate_claim_target

# Internal AI / fraud / adjuster data is never shown to the claimant.
STAFF_ONLY_FIELDS = ('ai_fraud_risk', 'ai_fraud_score', 'ai_fraud_flags', 'ai_analysis_raw', 'ai_relevance_ok',
                     'adjuster_notes', 'assigned_adjuster', 'adjuster_details', 'sla_due_at')


class ClaimDocumentSerializer(serializers.ModelSerializer):
    url = serializers.SerializerMethodField()
    thumbnail = serializers.SerializerMethodField()

    class Meta:
        model = ClaimDocument
        fields = ['id', 'doc_type', 'file_name', 'file_size', 'mime_type', 'is_ai_analyzed', 'ai_analysis',
                  'url', 'thumbnail', 'uploaded_at']
        read_only_fields = fields

    def get_url(self, obj):
        url = obj.file.url
        request = self.context.get('request')
        return request.build_absolute_uri(url) if request and url.startswith('/') else url

    def get_thumbnail(self, obj):
        return (obj.storage_metadata or {}).get('thumbnail_url', '')


class StatusHistorySerializer(serializers.ModelSerializer):
    changed_by_name = serializers.SerializerMethodField()

    class Meta:
        model = ClaimStatusHistory
        fields = ['id', 'from_status', 'to_status', 'changed_by_name', 'notes', 'changed_at']

    def get_changed_by_name(self, obj):
        return (obj.changed_by.get_full_name() or obj.changed_by.email) if obj.changed_by else 'System'


class PayoutSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payout
        fields = ['status', 'amount', 'transaction_id', 'failure_reason', 'initiated_at', 'completed_at']


def asset_summary(policy):
    if policy.vehicle:
        v = policy.vehicle
        return {'type': 'vehicle', 'name': f'{v.make} {v.model}', 'registration_number': v.registration_number}
    if policy.property:
        return {'type': 'property', 'name': policy.property.address[:60]}
    return {'type': policy.insurance_line, 'name': policy.policy_number}


class ClaimListSerializer(serializers.ModelSerializer):
    policy_number = serializers.CharField(source='policy.policy_number', read_only=True)
    asset = serializers.SerializerMethodField()
    claimant_name = serializers.CharField(source='claimant.get_full_name', read_only=True)

    class Meta:
        model = Claim
        fields = ['id', 'claim_number', 'status', 'insurance_line', 'incident_type', 'incident_date', 'ai_severity',
                  'ai_confidence_score', 'ai_fraud_risk', 'ai_fraud_score', 'claimed_amount', 'approved_amount',
                  'policy_number', 'asset', 'claimant_name', 'sla_due_at', 'created_at', 'updated_at']

    def get_asset(self, obj):
        return asset_summary(obj.policy)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not self.context['request'].user.is_claims_staff:
            for field in STAFF_ONLY_FIELDS:
                data.pop(field, None)
        return data


class ClaimDetailSerializer(serializers.ModelSerializer):
    documents = ClaimDocumentSerializer(many=True, read_only=True)
    status_history = StatusHistorySerializer(many=True, read_only=True)
    payout = PayoutSerializer(read_only=True)
    policy_details = PolicySerializer(source='policy', read_only=True)
    claimant_details = UserProfileSerializer(source='claimant', read_only=True)
    adjuster_details = UserProfileSerializer(source='assigned_adjuster', read_only=True)
    payout_account_last4 = serializers.CharField(read_only=True)
    report_url = serializers.SerializerMethodField()

    class Meta:
        model = Claim
        exclude = ['payout_account_number', 'payout_account_holder', 'payout_ifsc', 'report_file']

    def get_report_url(self, obj):
        if not obj.report_file:
            return ''
        url, request = obj.report_file.url, self.context.get('request')
        return request.build_absolute_uri(url) if request and url.startswith('/') else url      # absolute: the frontend is on another domain

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if not self.context['request'].user.is_claims_staff:
            for field in STAFF_ONLY_FIELDS:
                data.pop(field, None)
        return data


class ClaimWriteSerializer(serializers.ModelSerializer):
    class Meta:
        model = Claim
        fields = ['id', 'policy', 'incident_type', 'incident_date', 'incident_time', 'incident_location',
                  'incident_description', 'police_report_number', 'witness_details', 'patient_name', 'hospital_name',
                  'admission_date', 'discharge_date', 'diagnosis', 'pre_authorization_number', 'claimed_amount']
        read_only_fields = ['id']
        extra_kwargs = {'claimed_amount': {'required': True, 'allow_null': False}}

    def validate_claimed_amount(self, value):
        if value <= Decimal('0'):
            raise serializers.ValidationError('Claimed amount must be greater than zero.')
        return value

    def validate_incident_description(self, value):
        if len(value.strip()) < 20:
            raise serializers.ValidationError('Describe the incident in at least 20 characters.')
        return value.strip()

    def validate(self, attrs):
        user = self.context['request'].user
        policy = self.instance.policy if self.instance else attrs['policy']
        validate_claim_target(user, policy,
                              attrs.get('incident_date') or self.instance.incident_date,
                              attrs.get('incident_type') or self.instance.incident_type)
        if self.instance and 'policy' in attrs and attrs['policy'].pk != self.instance.policy_id:
            raise serializers.ValidationError({'policy': 'The policy of an existing claim cannot be changed.'})
        return attrs

    def create(self, validated_data):
        return Claim.objects.create(claimant=self.context['request'].user, **validated_data)


class AdjusterReviewSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=['approve', 'reject', 'request_info'])
    approved_amount = serializers.DecimalField(max_digits=12, decimal_places=2, required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=1000)
    rejection_reason = serializers.CharField(required=False, allow_blank=True, max_length=1000)

    def validate(self, data):
        if data['action'] == 'approve' and (not data.get('approved_amount') or data['approved_amount'] <= 0):
            raise serializers.ValidationError({'approved_amount': 'A positive approved amount is required.'})
        if data['action'] == 'reject' and not data.get('rejection_reason', '').strip():
            raise serializers.ValidationError({'rejection_reason': 'A rejection reason is required.'})
        return data


class BankDetailsSerializer(serializers.Serializer):
    account_holder = serializers.CharField(max_length=120)
    account_number = serializers.RegexField(r'^\d{9,18}$', error_messages={'invalid': 'Account number must be 9-18 digits.'})
    ifsc = serializers.CharField(max_length=11)

    def validate_ifsc(self, value):
        value = value.strip().upper()
        if not re.fullmatch(r'[A-Z]{4}0[A-Z0-9]{6}', value):
            raise serializers.ValidationError('Enter a valid IFSC code, e.g. HDFC0001234.')
        return value