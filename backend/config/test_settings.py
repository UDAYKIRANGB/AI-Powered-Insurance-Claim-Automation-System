import os
import tempfile

os.environ.setdefault('DEBUG', 'True')
os.environ.setdefault('DB_ENGINE', 'sqlite')
from .settings import *  # noqa

CELERY_TASK_ALWAYS_EAGER = True
PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']
MEDIA_ROOT = tempfile.mkdtemp(prefix='insureai-test-')
REST_FRAMEWORK = {**REST_FRAMEWORK, 'DEFAULT_THROTTLE_RATES': {k: '100000/min' for k in ('anon', 'user', 'auth', 'upload')}}
RAZORPAY_WEBHOOK_SECRET = 'test-webhook-secret'
CELERY_BROKER_URL = 'memory://'
