import hashlib
import hmac
import json

from django.conf import settings
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.claims.models import Payout

from .services import finalize_payout


class RazorpayWebhookView(APIView):
    """POST /api/payments/webhook/ - signature verified (HMAC-SHA256 of the raw body)."""
    authentication_classes, permission_classes, throttle_classes = [], [], []

    def post(self, request):
        secret = settings.RAZORPAY_WEBHOOK_SECRET
        expected = hmac.new(secret.encode(), request.body, hashlib.sha256).hexdigest() if secret else None
        if not expected or not hmac.compare_digest(expected, request.headers.get('X-Razorpay-Signature', '')):
            return Response({'error': 'Invalid signature.'}, status=status.HTTP_400_BAD_REQUEST)
        event = json.loads(request.body or b'{}')
        entity = (event.get('payload', {}).get('payout', {}) or {}).get('entity', {})
        payout = Payout.objects.filter(gateway_reference=entity.get('id', '')).first()
        if payout and event.get('event') == 'payout.processed':
            finalize_payout(payout.pk, True, transaction_id=entity.get('utr') or entity['id'])
        elif payout and event.get('event') in ('payout.failed', 'payout.reversed', 'payout.rejected'):
            finalize_payout(payout.pk, False, reason=str(entity.get('failure_reason') or event['event']))
        return Response({'ok': True})
