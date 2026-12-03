from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.db.models import Avg, Count, DurationField, ExpressionWrapper, F, Prefetch, Sum
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.ai_engine.imaging import dhash

from . import services
from .filters import ClaimFilter
from .models import PHOTO_DOC_TYPES, Claim, ClaimDocument, ClaimStatusHistory, Payout
from .permissions import IsClaimOwnerOrStaff, IsClaimsStaff
from .serializers import (AdjusterReviewSerializer, BankDetailsSerializer, ClaimDetailSerializer,
                          ClaimDocumentSerializer, ClaimListSerializer, ClaimWriteSerializer, StatusHistorySerializer)
from .uploads import sha256_of, validate_upload

EDITABLE = ('draft', 'additional_info')


class ClaimViewSet(viewsets.ModelViewSet):
    permission_classes = [*viewsets.ModelViewSet.permission_classes, IsClaimOwnerOrStaff]
    filterset_class = ClaimFilter
    search_fields = ['claim_number', 'incident_location', 'claimant__email', 'claimant__last_name']
    ordering_fields = ['created_at', 'updated_at', 'incident_date', 'claimed_amount', 'ai_fraud_score', 'sla_due_at']
    ordering = ['-created_at']
    http_method_names = ['get', 'post', 'patch', 'head', 'options']     # no PUT / DELETE
    throttle_scope = None                                               # per-action override (uploads)

    def get_serializer_class(self):
        if self.action == 'list':
            return ClaimListSerializer
        if self.action in ('create', 'partial_update'):
            return ClaimWriteSerializer
        return ClaimDetailSerializer

    def get_queryset(self):
        qs = Claim.objects.select_related('policy__vehicle', 'policy__property', 'claimant')
        if self.action == 'list':        # lean list payload: skip big text/JSON columns
            qs = qs.defer('incident_description', 'witness_details', 'diagnosis', 'ai_analysis_raw', 'adjuster_notes')
        else:
            qs = qs.select_related('assigned_adjuster', 'payout').prefetch_related(
                'documents', Prefetch('status_history', ClaimStatusHistory.objects.select_related('changed_by')))
        return qs if self.request.user.is_claims_staff else qs.filter(claimant=self.request.user)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            claim = serializer.save()
            ClaimStatusHistory.objects.create(claim=claim, to_status='draft', changed_by=request.user, notes='Claim created.')
        return Response(ClaimDetailSerializer(claim, context=self.get_serializer_context()).data, status=201)

    def partial_update(self, request, *args, **kwargs):
        claim = self.get_object()
        if claim.claimant_id != request.user.pk:
            raise PermissionDenied('Only the claimant can edit this claim.')
        if claim.status not in EDITABLE:
            raise ValidationError({'status': 'This claim can no longer be edited.'})
        serializer = ClaimWriteSerializer(claim, data=request.data, partial=True, context=self.get_serializer_context())
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(self._detail(claim.pk))

    def _detail(self, pk):
        claim = self.get_queryset().get(pk=pk) if self.action != 'list' else Claim.objects.get(pk=pk)
        return ClaimDetailSerializer(claim, context=self.get_serializer_context()).data

    @action(detail=True, methods=['post'])
    def submit(self, request, pk=None):
        services.submit_claim(self.get_object(), request.user)
        return Response(self._detail(pk))

    @action(detail=True, methods=['post'])
    def withdraw(self, request, pk=None):
        services.withdraw_claim(self.get_object(), request.user)
        return Response(self._detail(pk))

    @action(detail=True, methods=['post'])
    def review(self, request, pk=None):
        serializer = AdjusterReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.review_claim(self.get_object(), request.user, **serializer.validated_data)
        return Response(self._detail(pk))

    @action(detail=True, methods=['get'])
    def timeline(self, request, pk=None):
        history = self.get_object().status_history.select_related('changed_by')
        return Response(StatusHistorySerializer(history, many=True).data)

    @action(detail=True, methods=['post'], url_path='bank-details')
    def bank_details(self, request, pk=None):
        claim = self.get_object()
        if claim.claimant_id != request.user.pk:
            raise PermissionDenied('Only the claimant can add payout details.')
        serializer = BankDetailsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        Claim.objects.filter(pk=claim.pk).update(payout_account_holder=d['account_holder'],
                                                 payout_account_number=d['account_number'], payout_ifsc=d['ifsc'])
        return Response({'saved': True, 'account_last4': d['account_number'][-4:]})

    @action(detail=False, methods=['get'], permission_classes=[IsClaimsStaff])
    def queue(self, request):
        """Adjuster work queue: riskiest and most overdue first."""
        qs = self.get_queryset().filter(status='human_review').order_by(F('sla_due_at').asc(nulls_last=True), '-ai_fraud_score')
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(ClaimListSerializer(page, many=True, context=self.get_serializer_context()).data)

    @action(detail=True, methods=['post'], url_path='documents', parser_classes=[MultiPartParser, FormParser],
            throttle_classes=[ScopedRateThrottle], throttle_scope='upload')
    def upload_document(self, request, pk=None):
        claim = self.get_object()
        if claim.claimant_id != request.user.pk:
            raise PermissionDenied('Only the claimant can upload documents.')
        if claim.status not in EDITABLE:
            raise ValidationError({'status': 'Documents can only be added while the claim is a draft or awaiting information.'})
        upload, doc_type = request.FILES.get('file'), request.data.get('doc_type', 'other')
        if not upload:
            raise ValidationError({'file': 'No file provided.'})
        if doc_type not in dict(ClaimDocument.DOC_TYPES):
            raise ValidationError({'doc_type': 'Unknown document type.'})
        if claim.documents.count() >= settings.MAX_DOCUMENTS_PER_CLAIM:
            raise ValidationError({'file': f'A claim can have at most {settings.MAX_DOCUMENTS_PER_CLAIM} documents.'})
        mime = validate_upload(upload, doc_type)
        checksum = sha256_of(upload)
        if claim.documents.filter(checksum_sha256=checksum).exists():
            raise ValidationError({'file': 'This exact file was already uploaded to this claim.'})
        image_hash = dhash(upload) if doc_type in PHOTO_DOC_TYPES else ''
        upload.seek(0)
        doc = ClaimDocument.objects.create(claim=claim, doc_type=doc_type, file=upload, file_name=upload.name[:255],
                                           file_size=upload.size, mime_type=mime, checksum_sha256=checksum, image_hash=image_hash)

        def start():
            from apps.ocr.tasks import process_uploaded_document
            process_uploaded_document.delay(str(doc.pk))
        transaction.on_commit(start)
        return Response(ClaimDocumentSerializer(doc, context=self.get_serializer_context()).data, status=status.HTTP_201_CREATED)


class AdminDashboardView(APIView):
    """~9 cheap grouped queries, cached for 60 s."""
    permission_classes = [IsClaimsStaff]

    def get(self, request):
        data = cache.get('admin_dashboard_v1')
        if data is None:
            data = self.build()
            cache.set('admin_dashboard_v1', data, 60)
        return Response(data)

    @staticmethod
    def build():
        def grouped(field):
            return {row[field] or 'unknown': row['n'] for row in Claim.objects.values(field).annotate(n=Count('id'))}
        by_status = grouped('status')
        resolved = Claim.objects.filter(resolved_at__isnull=False, submitted_at__isnull=False).aggregate(
            avg=Avg(ExpressionWrapper(F('resolved_at') - F('submitted_at'), output_field=DurationField())))['avg']
        return {
            'total_claims': sum(by_status.values()), 'by_status': by_status,
            'by_line': grouped('insurance_line'), 'by_fraud_risk': grouped('ai_fraud_risk'),
            'by_severity': grouped('ai_severity'), 'pending_review': by_status.get('human_review', 0),
            'sla_breached': Claim.objects.filter(status='human_review', sla_due_at__lt=timezone.now()).count(),
            'auto_approved_today': ClaimStatusHistory.objects.filter(
                to_status='approved', changed_by__isnull=True, changed_at__date=timezone.localdate()).count(),
            'avg_resolution_hours': round(resolved / timedelta(hours=1), 1) if resolved else None,
            'paid_out_total': float(Payout.objects.filter(status='completed').aggregate(s=Sum('amount'))['s'] or 0),
        }
