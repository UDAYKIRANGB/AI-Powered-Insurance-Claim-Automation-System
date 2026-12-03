from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path
from django.views.static import serve
from django.views.decorators.cache import never_cache
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView

from apps.accounts import views as acc
from apps.claims.views import AdminDashboardView, ClaimViewSet
from apps.ocr import views as ocr
from apps.storage.views import DocumentView, StorageHealthView, health

router = DefaultRouter()
router.register('claims', ClaimViewSet, basename='claim')

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/health/', never_cache(health)),
    path('api/auth/register/', acc.RegisterView.as_view()),
    path('api/auth/login/', acc.LoginView.as_view()),
    path('api/auth/logout/', acc.LogoutView.as_view()),
    path('api/auth/token/refresh/', TokenRefreshView.as_view()),
    path('api/user/profile/', acc.UserProfileView.as_view()),
    path('api/user/dashboard/', acc.DashboardStatsView.as_view()),
    path('api/vehicles/', acc.VehicleListCreateView.as_view()),
    path('api/vehicles/<uuid:pk>/', acc.VehicleDetailView.as_view()),
    path('api/properties/', acc.PropertyListCreateView.as_view()),
    path('api/properties/<uuid:pk>/', acc.PropertyDetailView.as_view()),
    path('api/policies/', acc.PolicyListView.as_view()),
    path('api/policies/<uuid:pk>/', acc.PolicyDetailView.as_view()),
    path('api/', include(router.urls)),
    path('api/admin/dashboard/', AdminDashboardView.as_view()),
    path('api/documents/<uuid:doc_id>/', DocumentView.as_view()),
    path('api/storage/health/', StorageHealthView.as_view()),
    path('api/ocr/document/', ocr.DocumentOCRPreviewView.as_view()),
    path('api/ocr/claim/<uuid:claim_id>/process/', ocr.ClaimOCRRunView.as_view()),
    path('api/ocr/claim/<uuid:claim_id>/results/', ocr.ClaimOCRResultsView.as_view()),
    path('api/notifications/', include('apps.notifications.urls')),
    path('api/payments/', include('apps.payments.urls')),
]
if settings.SERVE_MEDIA:
    urlpatterns += [re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT})]