from rest_framework.permissions import BasePermission


class IsClaimsStaff(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_claims_staff)


class IsClaimOwnerOrStaff(BasePermission):
    def has_object_permission(self, request, view, obj):
        return request.user.is_claims_staff or obj.claimant_id == request.user.pk
