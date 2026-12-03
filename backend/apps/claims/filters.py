from django.utils import timezone
from django_filters import rest_framework as filters

from .models import Claim


class ClaimFilter(filters.FilterSet):
    status = filters.MultipleChoiceFilter(choices=Claim.STATUS_CHOICES)
    insurance_line = filters.CharFilter()
    fraud_risk = filters.CharFilter(field_name='ai_fraud_risk')
    created_after = filters.DateFilter(field_name='created_at', lookup_expr='date__gte')
    created_before = filters.DateFilter(field_name='created_at', lookup_expr='date__lte')
    min_amount = filters.NumberFilter(field_name='claimed_amount', lookup_expr='gte')
    max_amount = filters.NumberFilter(field_name='claimed_amount', lookup_expr='lte')
    assigned_to_me = filters.BooleanFilter(method='filter_mine')
    sla_breached = filters.BooleanFilter(method='filter_sla')

    class Meta:
        model = Claim
        fields = []

    def filter_mine(self, queryset, name, value):
        return queryset.filter(assigned_adjuster=self.request.user) if value else queryset

    def filter_sla(self, queryset, name, value):
        return queryset.filter(status='human_review', sla_due_at__lt=timezone.now()) if value else queryset
