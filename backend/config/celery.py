import os
from celery import Celery

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

app = Celery('insureai')
app.config_from_object('django.conf:settings', namespace='CELERY')
app.autodiscover_tasks()

app.conf.beat_schedule = {
    'requeue-stuck-ai-claims': {'task': 'apps.ai_engine.tasks.requeue_stuck_claims', 'schedule': 600.0},
    'policy-renewal-reminders': {'task': 'apps.notifications.tasks.send_renewal_reminders', 'schedule': 86400.0},
    'expire-stale-drafts': {'task': 'apps.claims.tasks.expire_stale_drafts', 'schedule': 86400.0},
}
