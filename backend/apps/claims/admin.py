from django.contrib import admin

from .models import Claim, ClaimDocument, ClaimStatusHistory, Payout


class DocumentInline(admin.TabularInline):
    model, extra, can_delete = ClaimDocument, 0, False
    fields = readonly_fields = ('doc_type', 'file_name', 'is_ai_analyzed', 'uploaded_at')


@admin.register(Claim)
class ClaimAdmin(admin.ModelAdmin):
    list_display = ('claim_number', 'insurance_line', 'status', 'ai_fraud_risk', 'claimed_amount', 'created_at')
    list_filter = ('status', 'insurance_line', 'ai_fraud_risk')
    search_fields = ('claim_number', 'claimant__email')
    raw_id_fields = ('policy', 'claimant', 'assigned_adjuster')
    readonly_fields = ('claim_number', 'status')       # status changes go through the workflow service
    inlines = [DocumentInline]


admin.site.register(Payout)
admin.site.register(ClaimStatusHistory)
