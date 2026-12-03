from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Policy, Property, User, Vehicle


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    list_display = ('email', 'first_name', 'last_name', 'role', 'is_active')
    list_filter = ('role', 'is_active')
    search_fields = ('email', 'first_name', 'last_name')
    ordering = ('email',)
    fieldsets = UserAdmin.fieldsets + (('InsureAI', {'fields': ('role', 'phone', 'is_phone_verified')}),)


@admin.register(Vehicle)
class VehicleAdmin(admin.ModelAdmin):
    list_display = ('registration_number', 'make', 'model', 'year', 'owner')
    search_fields = ('registration_number', 'owner__email')
    raw_id_fields = ('owner',)


@admin.register(Property)
class PropertyAdmin(admin.ModelAdmin):
    list_display = ('address', 'city', 'property_type', 'owner')
    raw_id_fields = ('owner',)


@admin.register(Policy)
class PolicyAdmin(admin.ModelAdmin):
    list_display = ('policy_number', 'insurance_line', 'status', 'user', 'start_date', 'end_date')
    list_filter = ('insurance_line', 'status')
    search_fields = ('policy_number', 'user__email')
    raw_id_fields = ('user', 'vehicle', 'property')
