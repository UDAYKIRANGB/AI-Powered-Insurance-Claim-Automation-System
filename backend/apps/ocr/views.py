import os
import tempfile

from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.claims.models import Claim, ClaimDocument
from apps.claims.uploads import validate_upload

from .services import process_claim_documents, process_document


class DocumentOCRPreviewView(APIView):
    """POST /api/ocr/document/  - live preview: OCR a file without attaching it to a claim."""
    parser_classes = [MultiPartParser, FormParser]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'upload'

    def post(self, request):
        upload, doc_type = request.FILES.get('file'), request.data.get('doc_type', 'other')
        if not upload:
            raise ValidationError({'file': 'No file provided.'})
        validate_upload(upload, doc_type)
        suffix = os.path.splitext(upload.name)[1].lower()
        with tempfile.NamedTemporaryFile(suffix=suffix) as tmp:         # auto-deleted
            for chunk in upload.chunks():
                tmp.write(chunk)
            tmp.flush()
            result = process_document(tmp.name, doc_type)
        return Response({'success': result.success, 'doc_type': doc_type, 'confidence': round(result.confidence * 100, 1),
                         'extracted': result.extracted, 'warnings': result.warnings, 'error': result.error})


def _claim_for(request, claim_id):
    claim = Claim.objects.filter(pk=claim_id).first()
    if not claim or not (request.user.is_claims_staff or claim.claimant_id == request.user.pk):
        raise ValidationError({'claim': 'Claim not found.'})
    return claim


class ClaimOCRRunView(APIView):
    """POST /api/ocr/claim/<id>/process/ - OCR any documents not yet read."""

    def post(self, request, claim_id):
        claim = _claim_for(request, claim_id)
        return Response({'processed': process_claim_documents(claim.pk)}, status=status.HTTP_200_OK)


class ClaimOCRResultsView(APIView):
    """GET /api/ocr/claim/<id>/results/"""

    def get(self, request, claim_id):
        claim = _claim_for(request, claim_id)
        docs = ClaimDocument.objects.filter(claim=claim, is_ai_analyzed=True).values('id', 'doc_type', 'file_name', 'ai_analysis')
        return Response({'documents': list(docs)})
