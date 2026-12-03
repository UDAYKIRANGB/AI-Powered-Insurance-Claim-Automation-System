from django.db import connection
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.claims.models import ClaimDocument

from . import services

EDITABLE = ('draft', 'additional_info')


def _document(request, doc_id):
    doc = ClaimDocument.objects.select_related('claim').filter(pk=doc_id).first()
    if not doc or not (request.user.is_claims_staff or doc.claim.claimant_id == request.user.pk):
        raise ValidationError({'document': 'Document not found.'})
    return doc


class DocumentView(APIView):
    """GET -> short-lived signed URL (S3 presigned / local media). DELETE -> remove file (claimant, editable claims only)."""

    def get(self, request, doc_id):
        doc = _document(request, doc_id)
        url = doc.file.url
        return Response({'url': request.build_absolute_uri(url) if url.startswith('/') else url, 'expires_in': 3600})

    def delete(self, request, doc_id):
        doc = _document(request, doc_id)
        if doc.claim.claimant_id != request.user.pk or doc.claim.status not in EDITABLE:
            raise PermissionDenied('This document can no longer be removed.')
        public_id = (doc.storage_metadata or {}).get('public_id')
        if public_id and services.cloudinary_configured():
            services.delete_photo(public_id)
        doc.file.delete(save=False)
        doc.delete()
        return Response(status=204)


class StorageHealthView(APIView):
    def get(self, request):
        if not request.user.is_claims_staff:
            raise PermissionDenied()
        return Response({'cloudinary_configured': services.cloudinary_configured()})


def health(request):
    from django.http import JsonResponse
    try:
        connection.ensure_connection()
        return JsonResponse({'status': 'ok'})
    except Exception:
        return JsonResponse({'status': 'database unavailable'}, status=503)
