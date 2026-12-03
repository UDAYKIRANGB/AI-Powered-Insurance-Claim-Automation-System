from django.contrib.auth import authenticate
from django.db.models import Count, Q, Sum
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from .models import Policy, Property, Vehicle
from .serializers import (PolicySerializer, PropertySerializer, RegisterSerializer, UserProfileSerializer,
                          VehicleSerializer)


def token_response(user, code=status.HTTP_200_OK):
    refresh = RefreshToken.for_user(user)
    return Response({'user': UserProfileSerializer(user).data,
                     'tokens': {'refresh': str(refresh), 'access': str(refresh.access_token)}}, status=code)


class RegisterView(generics.CreateAPIView):
    serializer_class = RegisterSerializer
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'auth'

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return token_response(serializer.save(), status.HTTP_201_CREATED)


class LoginView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'auth'

    def post(self, request):
        user = authenticate(request, username=(request.data.get('email') or '').strip().lower(),
                            password=request.data.get('password'))
        if not user:
            return Response({'error': 'Invalid email or password.'}, status=status.HTTP_401_UNAUTHORIZED)
        return token_response(user)


class LogoutView(APIView):
    permission_classes = [permissions.AllowAny]       # possession of the refresh token is the credential
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'auth'

    def post(self, request):
        try:
            RefreshToken(request.data.get('refresh')).blacklist()
        except TokenError:
            pass
        return Response(status=status.HTTP_204_NO_CONTENT)


class UserProfileView(generics.RetrieveUpdateAPIView):
    serializer_class = UserProfileSerializer

    def get_object(self):
        return self.request.user


class OwnedListCreate(generics.ListCreateAPIView):
    pagination_class = None
    model = None

    def get_queryset(self):
        return self.model.objects.filter(owner=self.request.user)

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)


class OwnedDetail(generics.RetrieveUpdateDestroyAPIView):
    model = None

    def get_queryset(self):
        return self.model.objects.filter(owner=self.request.user)


class VehicleListCreateView(OwnedListCreate):
    serializer_class, model = VehicleSerializer, Vehicle


class VehicleDetailView(OwnedDetail):
    serializer_class, model = VehicleSerializer, Vehicle


class PropertyListCreateView(OwnedListCreate):
    serializer_class, model = PropertySerializer, Property


class PropertyDetailView(OwnedDetail):
    serializer_class, model = PropertySerializer, Property


class PolicyListView(generics.ListAPIView):
    serializer_class = PolicySerializer
    pagination_class = None

    def get_queryset(self):
        qs = Policy.objects.filter(user=self.request.user).select_related('vehicle', 'property')
        for param, field in (('line', 'insurance_line'), ('status', 'status')):
            if self.request.query_params.get(param):
                qs = qs.filter(**{field: self.request.query_params[param]})
        return qs.order_by('-start_date')


class PolicyDetailView(generics.RetrieveAPIView):
    serializer_class = PolicySerializer

    def get_queryset(self):
        return Policy.objects.filter(user=self.request.user).select_related('vehicle', 'property')


class DashboardStatsView(APIView):
    """Two aggregate queries instead of loading rows into Python."""

    def get(self, request):
        from apps.claims.models import Claim
        paid = Q(status__in=['approved', 'payout_initiated', 'settled'])
        claims = Claim.objects.filter(claimant=request.user).aggregate(
            total_claims=Count('id'),
            pending_claims=Count('id', filter=Q(status__in=['ai_review', 'human_review', 'additional_info'])),
            approved_claims=Count('id', filter=Q(status='approved')),
            settled_claims=Count('id', filter=Q(status='settled')),
            total_claimed=Sum('claimed_amount'), total_approved=Sum('approved_amount', filter=paid))
        policies = Policy.objects.filter(user=request.user).aggregate(
            total_policies=Count('id'), active_policies=Count('id', filter=Q(status='active')))
        return Response({**policies, **{k: (v or 0) for k, v in claims.items()}})
