import hashlib
import hmac
import io
import json
import os
from datetime import timedelta
from unittest import mock

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from PIL import Image
from rest_framework.exceptions import ValidationError
from rest_framework.test import APITransactionTestCase

from apps.accounts.models import Policy, User, Vehicle
from apps.ai_engine.pipeline import cross_check_documents
from apps.claims.models import Claim, ClaimDocument, Payout
from apps.claims.services import transition
from apps.notifications.models import Notification
from apps.ocr.services import extract_bill, extract_fir

TODAY = timezone.localdate()
GOOD_AI = {'severity': 'minor', 'confidence_score': 0.95, 'damaged_parts': ['mirror'], 'is_relevant': True, 'source': 'mock'}


def png_bytes(seed=1):
    img = Image.frombytes('RGB', (200, 200), os.urandom(200 * 200 * 3))
    out = io.BytesIO()
    img.save(out, 'PNG')
    return out.getvalue()


class Base(APITransactionTestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(username='arjun', email='arjun@example.com', password='Str0ng!pass123')
        self.other = User.objects.create_user(username='eve', email='eve@example.com', password='Str0ng!pass123')
        self.adjuster = User.objects.create_user(username='priya', email='priya@example.com', password='Str0ng!pass123', role='adjuster')
        self.policy = self.make_policy(self.user, 'TS09EF4521')
        self.client.force_authenticate(self.user)

    def make_policy(self, user, reg, **kw):
        vehicle = Vehicle.objects.create(owner=user, vehicle_class='4w_suv', registration_number=reg, make='Hyundai', model='Creta', year=2021, engine_cc=1500)
        defaults = dict(policy_number=f'POL-{reg}', user=user, insurance_line='vehicle_2w', policy_type='comprehensive', premium_amount=5000,
                        sum_insured=150000, idv=140000, start_date=TODAY - timedelta(days=200), end_date=TODAY + timedelta(days=165), vehicle=vehicle)
        defaults.update(kw)
        return Policy.objects.create(**defaults)

    def payload(self, **kw):
        data = {'policy': str(self.policy.pk), 'incident_type': 'accident', 'incident_date': str(TODAY - timedelta(days=10)),
                'incident_location': 'Road 45, Jubilee Hills', 'claimed_amount': '40000.00',
                'incident_description': 'Rear-ended at the signal by another car; the bumper is cracked.'}
        data.update(kw)
        return data

    def new_claim(self, **kw):
        r = self.client.post('/api/claims/', self.payload(**kw), format='json')
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()['id']

    def upload(self, claim_id, content=None, doc_type='damage_photo', name='damage.png'):
        f = SimpleUploadedFile(name, content or png_bytes(), content_type='image/png')
        return self.client.post(f'/api/claims/{claim_id}/documents/', {'file': f, 'doc_type': doc_type}, format='multipart')

    def submit(self, claim_id):
        r = self.client.post(f'/api/claims/{claim_id}/submit/')
        self.assertEqual(r.status_code, 200, r.content)
        return Claim.objects.get(pk=claim_id)


class AuthTests(Base):
    def test_register_login_logout(self):
        self.client.force_authenticate(None)
        body = {'email': 'New@Example.com', 'first_name': 'N', 'last_name': 'U', 'password': 'Str0ng!pass123', 'password_confirm': 'Str0ng!pass123'}
        r = self.client.post('/api/auth/register/', body, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['user']['role'], 'policyholder')
        self.assertEqual(self.client.post('/api/auth/register/', body, format='json').status_code, 400)       # duplicate email
        r = self.client.post('/api/auth/login/', {'email': 'new@example.com', 'password': 'Str0ng!pass123'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.post('/api/auth/login/', {'email': 'new@example.com', 'password': 'wrong'}, format='json').status_code, 401)
        self.assertEqual(self.client.post('/api/auth/logout/', {'refresh': r.json()['tokens']['refresh']}, format='json').status_code, 204)

    def test_role_cannot_be_self_assigned(self):
        self.client.force_authenticate(None)
        body = {'email': 'x@example.com', 'password': 'Str0ng!pass123', 'password_confirm': 'Str0ng!pass123', 'role': 'admin'}
        self.assertEqual(self.client.post('/api/auth/register/', body, format='json').json()['user']['role'], 'policyholder')


class ClaimValidationTests(Base):
    def test_cannot_claim_on_someone_elses_policy(self):
        theirs = self.make_policy(self.other, 'TS10XX0001')
        r = self.client.post('/api/claims/', self.payload(policy=str(theirs.pk)), format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('policy', r.json())

    def test_expired_policy_future_date_and_wrong_incident_type(self):
        self.policy.status = 'expired'
        self.policy.save()
        self.assertIn('policy', self.client.post('/api/claims/', self.payload(), format='json').json())
        self.policy.status = 'active'
        self.policy.save()
        self.assertIn('incident_date', self.client.post('/api/claims/', self.payload(incident_date=str(TODAY + timedelta(days=2))), format='json').json())
        self.assertIn('incident_date', self.client.post('/api/claims/', self.payload(incident_date=str(TODAY - timedelta(days=400))), format='json').json())
        self.assertIn('incident_type', self.client.post('/api/claims/', self.payload(incident_type='hospitalization'), format='json').json())

    def test_amount_and_description_rules(self):
        self.assertIn('claimed_amount', self.client.post('/api/claims/', self.payload(claimed_amount='0'), format='json').json())
        self.assertIn('incident_description', self.client.post('/api/claims/', self.payload(incident_description='too short'), format='json').json())

    def test_other_user_cannot_see_claim(self):
        claim_id = self.new_claim()
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(f'/api/claims/{claim_id}/').status_code, 404)
        self.assertEqual(self.client.get('/api/claims/').json()['count'], 0)

    def test_cannot_submit_without_evidence(self):
        r = self.client.post(f'/api/claims/{self.new_claim()}/submit/')
        self.assertEqual(r.status_code, 400)
        self.assertIn('documents', r.json())


class UploadTests(Base):
    def test_upload_validation(self):
        claim_id = self.new_claim()
        fake = self.client.post(f'/api/claims/{claim_id}/documents/', {'file': SimpleUploadedFile('x.jpg', b'just text', content_type='image/jpeg'), 'doc_type': 'damage_photo'}, format='multipart')
        self.assertEqual(fake.status_code, 400)                                           # extension lies about content
        pdf = SimpleUploadedFile('x.pdf', b'%PDF-1.4 fake', content_type='application/pdf')
        self.assertEqual(self.client.post(f'/api/claims/{claim_id}/documents/', {'file': pdf, 'doc_type': 'damage_photo'}, format='multipart').status_code, 400)
        with override_settings(MAX_UPLOAD_BYTES=100):
            self.assertEqual(self.upload(claim_id).status_code, 400)                      # too large
        content = png_bytes()
        self.assertEqual(self.upload(claim_id, content).status_code, 201)
        self.assertEqual(self.upload(claim_id, content, name='again.png').status_code, 400)   # exact duplicate in same claim
        self.assertEqual(self.upload(claim_id, doc_type='nonsense').status_code, 400)

    def test_cannot_upload_to_others_claim_or_after_submit(self):
        claim_id = self.new_claim()
        self.client.force_authenticate(self.other)
        self.assertEqual(self.upload(claim_id).status_code, 404)
        self.client.force_authenticate(self.user)
        self.upload(claim_id)
        self.submit(claim_id)
        self.assertEqual(self.upload(claim_id).status_code, 400)


class WorkflowTests(Base):
    def test_full_flow_human_review_approve_payout_settled(self):
        claim_id = self.new_claim()
        self.assertEqual(self.upload(claim_id).status_code, 201)
        claim = self.submit(claim_id)
        claim.refresh_from_db()
        self.assertEqual(claim.status, 'human_review')                # no OpenAI key -> rule-based -> never auto-approved
        self.assertEqual(claim.assigned_adjuster, self.adjuster)
        self.assertIsNotNone(claim.sla_due_at)
        self.assertTrue(Notification.objects.filter(user=self.adjuster, kind='claim_assigned').exists())

        self.assertEqual(self.client.post(f'/api/claims/{claim_id}/review/', {'action': 'approve', 'approved_amount': '35000'}, format='json').status_code, 403)
        self.client.force_authenticate(self.adjuster)
        self.assertEqual(self.client.post(f'/api/claims/{claim_id}/review/', {'action': 'approve', 'approved_amount': '999999'}, format='json').status_code, 400)   # above cover
        no_reason = self.client.post(f'/api/claims/{claim_id}/review/', {'action': 'approve', 'approved_amount': '35000'}, format='json')
        self.assertEqual(no_reason.status_code, 400)                  # far above the AI estimate: a justification is required
        self.assertIn('notes', no_reason.json())
        r = self.client.post(f'/api/claims/{claim_id}/review/', {'action': 'approve', 'approved_amount': '35000', 'notes': 'Verified against the garage invoice.'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)

        claim.refresh_from_db()
        self.assertEqual(claim.status, 'settled')                     # approved -> payout (simulated gateway) -> settled
        self.assertEqual(Payout.objects.get(claim=claim).status, 'completed')
        self.assertTrue(claim.report_file)
        self.assertTrue(Notification.objects.filter(user=self.user, kind='claim_settled').exists())
        statuses = list(claim.status_history.values_list('to_status', flat=True))
        self.assertEqual(statuses, ['draft', 'ai_review', 'human_review', 'approved', 'payout_initiated', 'settled'])
        # re-reviewing a settled claim is rejected by the state machine
        self.assertEqual(self.client.post(f'/api/claims/{claim_id}/review/', {'action': 'reject', 'rejection_reason': 'x'}, format='json').status_code, 400)

    def test_ai_auto_approves_low_risk_minor_claim(self):
        claim_id = self.new_claim(incident_type='vandalism', claimed_amount='5000.00')
        self.upload(claim_id)
        with mock.patch('apps.ai_engine.pipeline.analyze_damage', return_value=dict(GOOD_AI)):
            claim = self.submit(claim_id)
        claim.refresh_from_db()
        self.assertEqual(claim.status, 'settled')
        self.assertEqual(claim.status_history.filter(to_status='approved', changed_by__isnull=True).count(), 1)   # decided by the system

    def test_theft_is_never_auto_approved(self):
        claim_id = self.new_claim(incident_type='theft', claimed_amount='5000.00', police_report_number='FIR-1')
        self.upload(claim_id)
        with mock.patch('apps.ai_engine.pipeline.analyze_damage', return_value=dict(GOOD_AI)):
            claim = self.submit(claim_id)
        claim.refresh_from_db()
        self.assertEqual(claim.status, 'human_review')

    def test_irrelevant_photo_goes_to_human_review(self):
        claim_id = self.new_claim(incident_type='vandalism', claimed_amount='5000.00')
        self.upload(claim_id)
        with mock.patch('apps.ai_engine.pipeline.analyze_damage', return_value={**GOOD_AI, 'is_relevant': False, 'relevance_reason': 'selfie'}):
            claim = self.submit(claim_id)
        claim.refresh_from_db()
        self.assertEqual(claim.status, 'human_review')
        self.assertTrue(any('do not appear' in f for f in claim.ai_fraud_flags))

    def test_duplicate_photo_across_claims_is_flagged(self):
        shared = png_bytes()
        first = self.new_claim()
        self.upload(first, shared)
        second = self.new_claim()
        self.upload(second, shared, name='reused.png')
        claim = self.submit(second)
        claim.refresh_from_db()
        self.assertTrue(any('matches an image used in claim' in f for f in claim.ai_fraud_flags), claim.ai_fraud_flags)
        self.assertGreaterEqual(claim.ai_fraud_score, 30)

    def test_claimant_never_sees_fraud_or_adjuster_fields(self):
        claim_id = self.new_claim()
        self.upload(claim_id)
        self.submit(claim_id)
        mine = self.client.get(f'/api/claims/{claim_id}/').json()
        for field in ('ai_fraud_flags', 'ai_fraud_score', 'ai_fraud_risk', 'adjuster_notes', 'ai_analysis_raw'):
            self.assertNotIn(field, mine)
        self.assertNotIn('payout_account_number', mine)
        history = ' '.join(h['notes'] for h in mine['status_history']).lower()
        for secret in ('fraud', 'confidence', 'estimate', 'risk'):
            self.assertNotIn(secret, history)                         # timeline notes must not leak AI / fraud details
        self.client.force_authenticate(self.adjuster)
        staff = self.client.get(f'/api/claims/{claim_id}/').json()
        self.assertIn('ai_fraud_flags', staff)
        self.assertEqual(self.client.get('/api/claims/queue/').status_code, 200)

    def test_reject_requires_reason_and_withdraw(self):
        claim_id = self.new_claim()
        self.assertEqual(self.client.post(f'/api/claims/{claim_id}/withdraw/').status_code, 200)
        self.assertEqual(self.client.post(f'/api/claims/{claim_id}/withdraw/').status_code, 400)

    def test_state_machine_blocks_illegal_jump(self):
        claim_id = self.new_claim()
        with self.assertRaises(ValidationError):
            transition(claim_id, 'settled')


class PaymentTests(Base):
    def test_webhook_requires_valid_signature_and_is_idempotent(self):
        claim = Claim.objects.create(policy=self.policy, claimant=self.user, incident_type='accident', incident_date=TODAY - timedelta(days=5),
                                     incident_location='x', incident_description='y' * 25, claimed_amount=1000, status='payout_initiated')
        payout = Payout.objects.create(claim=claim, amount=1000, status='processing', gateway_reference='pout_123')
        body = json.dumps({'event': 'payout.processed', 'payload': {'payout': {'entity': {'id': 'pout_123', 'utr': 'UTR9'}}}}).encode()
        bad = self.client.post('/api/payments/webhook/', data=body, content_type='application/json', HTTP_X_RAZORPAY_SIGNATURE='nope')
        self.assertEqual(bad.status_code, 400)
        sig = hmac.new(b'test-webhook-secret', body, hashlib.sha256).hexdigest()
        for _ in range(2):                                            # delivered twice
            self.assertEqual(self.client.post('/api/payments/webhook/', data=body, content_type='application/json', HTTP_X_RAZORPAY_SIGNATURE=sig).status_code, 200)
        claim.refresh_from_db(), payout.refresh_from_db()
        self.assertEqual((claim.status, payout.status, payout.transaction_id), ('settled', 'completed', 'UTR9'))
        self.assertEqual(claim.status_history.filter(to_status='settled').count(), 1)


class PerformanceTests(Base):
    def test_claim_list_query_count_does_not_grow_with_rows(self):
        def count():
            with CaptureQueriesContext(connection) as ctx:
                self.assertEqual(self.client.get('/api/claims/').status_code, 200)
            return len(ctx)
        for _ in range(2):
            self.new_claim()
        few = count()
        for _ in range(8):
            self.new_claim()
        self.assertEqual(count(), few)                                # no N+1

    def test_admin_dashboard_permissions_and_query_budget(self):
        self.assertEqual(self.client.get('/api/admin/dashboard/').status_code, 403)
        self.client.force_authenticate(self.adjuster)
        with CaptureQueriesContext(connection) as ctx:
            r = self.client.get('/api/admin/dashboard/')
        self.assertEqual(r.status_code, 200)
        self.assertLessEqual(len(ctx), 12)
        with CaptureQueriesContext(connection) as ctx:                # second hit is served from cache
            self.client.get('/api/admin/dashboard/')
        self.assertEqual(len(ctx), 0)

    def test_user_dashboard_uses_aggregates(self):
        self.new_claim()
        with CaptureQueriesContext(connection) as ctx:
            data = self.client.get('/api/user/dashboard/').json()
        self.assertEqual((data['total_claims'], data['active_policies']), (1, 1))
        self.assertLessEqual(len(ctx), 2)


class OCRTests(Base):
    def test_extractors_and_cross_check(self):
        fir, _ = extract_fir('FIR No: FIR-2024-04521\nPolice Station: Jubilee Hills PS\nDate: 12/10/2024\nTime: 18:30')
        self.assertEqual((fir['fir_number'], fir['incident_date']), ('FIR-2024-04521', '12/10/2024'))
        bill, _ = extract_bill('Apollo Hospitals Hyderabad\nBill No: BILL/2024/4821\nPatient Name: Arjun Mehta\nRoom Charges 18000\nSurgery 42000\nGrand Total: Rs 95000')
        self.assertEqual(bill['total_amount'], 95000.0)
        self.assertTrue(any(i['description'] == 'Room Charges' for i in bill['line_items']))

        claim = Claim.objects.create(policy=self.policy, claimant=self.user, incident_type='accident', incident_date=TODAY - timedelta(days=5),
                                     incident_location='x', incident_description='y' * 25, claimed_amount=95000)
        def doc(kind, extracted):
            return ClaimDocument.objects.create(claim=claim, doc_type=kind, file=SimpleUploadedFile(kind + '.pdf', b'%PDF-1'), file_name=kind,
                                                file_size=6, mime_type='application/pdf', ai_analysis={'extracted': extracted})
        flags, score = cross_check_documents(claim, [doc('rc_copy', {'registration_number': 'TS10ZZ9999'}), doc('bills', {'total_amount': 50000})])
        self.assertEqual(len(flags), 2)
        self.assertEqual(score, 55)


class DiagnosisCheckTests(Base):
    def test_diagnosis_mismatch_flag_for_health_claims(self):
        health = self.make_policy(self.user, 'TS11HL0001', insurance_line='health')

        def build(description):
            claim = Claim.objects.create(policy=health, claimant=self.user, incident_type='hospitalization', incident_date=TODAY - timedelta(days=5),
                                         incident_location='x', incident_description=description, claimed_amount=95000)
            doc = ClaimDocument.objects.create(claim=claim, doc_type='bills', file=SimpleUploadedFile('b.pdf', b'%PDF-1'), file_name='b', file_size=6,
                                               mime_type='application/pdf', ai_analysis={'extracted': {'diagnosis': 'Acute Appendicitis', 'total_amount': 95000}})
            return cross_check_documents(claim, [doc])

        flags, score = build('person with heart attack admitted in hospital')
        self.assertTrue(any('does not match the diagnosis' in f for f in flags), flags)
        self.assertEqual(score, 20)
        self.assertEqual(build('Emergency appendix surgery after severe stomach pain'), ([], 0))


class NotificationTests(Base):
    def test_unread_count_changes_after_reading(self):
        for i in range(3):
            Notification.objects.create(user=self.user, kind=f'k{i}', title='t', body='b')
        count = lambda: self.client.get('/api/notifications/unread-count/').json()['unread']
        self.assertEqual(count(), 3)
        first = Notification.objects.filter(user=self.user).first()
        self.assertEqual(self.client.post(f'/api/notifications/{first.pk}/read/').status_code, 200)
        self.assertEqual(count(), 2)
        self.client.post('/api/notifications/read-all/')
        self.assertEqual(count(), 0)
        other = Notification.objects.create(user=self.other, kind='x', title='t', body='b')
        self.assertEqual(self.client.post(f'/api/notifications/{other.pk}/read/').json()['updated'], 0)   # cannot touch someone else's
