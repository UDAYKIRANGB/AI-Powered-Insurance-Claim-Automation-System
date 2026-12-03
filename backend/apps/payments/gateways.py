"""Payout gateways. 'simulated' completes instantly (dev/tests); 'razorpayx' calls the RazorpayX API."""
import requests
from django.conf import settings


class GatewayError(Exception):
    """Transient failure (network / 5xx): the task retries."""


class PermanentGatewayError(Exception):
    """Rejected by the gateway or bad data: the payout is marked failed."""


class SimulatedGateway:
    def send(self, payout, claim):
        return {'reference': f'SIM-{payout.idempotency_key.hex[:10].upper()}', 'completed': True}


class RazorpayXGateway:
    base = 'https://api.razorpay.com/v1'

    def _post(self, path, payload, headers=None):
        try:
            r = requests.post(self.base + path, json=payload, headers=headers or {}, timeout=20,
                              auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET))
        except requests.RequestException as exc:
            raise GatewayError(str(exc))
        if r.status_code >= 500:
            raise GatewayError(f'Gateway error {r.status_code}')
        if r.status_code >= 400:
            raise PermanentGatewayError(r.text[:300])
        return r.json()

    def send(self, payout, claim):
        if not (claim.payout_account_number and claim.payout_ifsc):
            raise PermanentGatewayError('Bank details are missing.')
        holder = claim.payout_account_holder or claim.claimant.get_full_name()
        contact = self._post('/contacts', {'name': holder, 'email': claim.claimant.email, 'type': 'customer',
                                           'reference_id': str(claim.pk)})
        fund = self._post('/fund_accounts', {'contact_id': contact['id'], 'account_type': 'bank_account', 'bank_account': {
            'name': holder, 'ifsc': claim.payout_ifsc, 'account_number': claim.payout_account_number}})
        result = self._post('/payouts', {
            'account_number': settings.RAZORPAYX_ACCOUNT_NUMBER, 'fund_account_id': fund['id'],
            'amount': int(payout.amount * 100), 'currency': 'INR', 'mode': 'IMPS', 'purpose': 'payout',
            'queue_if_low_balance': True, 'reference_id': str(payout.idempotency_key), 'narration': claim.claim_number[:30]},
            headers={'X-Payout-Idempotency': str(payout.idempotency_key)})      # safe to retry: no double payment
        return {'reference': result['id'], 'completed': result.get('status') == 'processed'}


def get_gateway():
    return RazorpayXGateway() if settings.PAYOUT_GATEWAY == 'razorpayx' else SimulatedGateway()
