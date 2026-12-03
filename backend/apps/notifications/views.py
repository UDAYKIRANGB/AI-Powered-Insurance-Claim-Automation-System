from rest_framework import generics, serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Notification


class NotificationSerializer(serializers.ModelSerializer):
    claim_number = serializers.CharField(source='claim.claim_number', default=None, read_only=True)

    class Meta:
        model = Notification
        fields = ['id', 'kind', 'title', 'body', 'is_read', 'claim', 'claim_number', 'created_at']


class NotificationListView(generics.ListAPIView):
    serializer_class = NotificationSerializer

    def get_queryset(self):
        qs = Notification.objects.filter(user=self.request.user).select_related('claim')
        return qs.filter(is_read=False) if self.request.query_params.get('unread') else qs


class UnreadCountView(APIView):
    def get(self, request):
        return Response({'unread': Notification.objects.filter(user=request.user, is_read=False).count()})


class MarkReadView(APIView):
    def post(self, request, pk=None):
        qs = Notification.objects.filter(user=request.user, is_read=False)
        updated = (qs.filter(pk=pk) if pk else qs).update(is_read=True)
        return Response({'updated': updated})
