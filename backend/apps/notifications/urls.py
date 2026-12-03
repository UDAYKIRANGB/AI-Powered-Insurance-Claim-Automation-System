from django.urls import path

from .views import MarkReadView, NotificationListView, UnreadCountView

urlpatterns = [
    path('', NotificationListView.as_view()),
    path('unread-count/', UnreadCountView.as_view()),
    path('read-all/', MarkReadView.as_view()),
    path('<uuid:pk>/read/', MarkReadView.as_view()),
]
