"""InsureAI settings. Secrets come from environment variables (see .env.example)."""
import os
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()
BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name, default=False):
    return os.getenv(name, str(default)).strip().lower() in ('1', 'true', 'yes', 'on')


def env_list(name, default=''):
    return [v.strip() for v in os.getenv(name, default).split(',') if v.strip()]


DEBUG = env_bool('DEBUG', False)
SECRET_KEY = os.getenv('DJANGO_SECRET_KEY', '')
if not SECRET_KEY:
    if not DEBUG:
        raise RuntimeError('Set DJANGO_SECRET_KEY (or DEBUG=True for local development).')
    SECRET_KEY = 'insecure-development-key'
ALLOWED_HOSTS = env_list('ALLOWED_HOSTS', 'localhost,127.0.0.1')
RENDER_HOST = os.getenv('RENDER_EXTERNAL_HOSTNAME', '')          # Render sets this automatically for the service's public address
if RENDER_HOST:
    ALLOWED_HOSTS.append(RENDER_HOST)
CSRF_TRUSTED_ORIGINS = env_list('CSRF_TRUSTED_ORIGINS') + ([f'https://{RENDER_HOST}'] if RENDER_HOST else [])

INSTALLED_APPS = [
    'django.contrib.admin', 'django.contrib.auth', 'django.contrib.contenttypes',
    'django.contrib.sessions', 'django.contrib.messages', 'django.contrib.staticfiles',
    'rest_framework', 'rest_framework_simplejwt.token_blacklist', 'corsheaders',
    'django_filters', 'django_celery_beat',
    'apps.accounts', 'apps.claims', 'apps.ai_engine', 'apps.ocr',
    'apps.notifications', 'apps.payments', 'apps.storage',
]

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]
ROOT_URLCONF = 'config.urls'
WSGI_APPLICATION = 'config.wsgi.application'
AUTH_USER_MODEL = 'accounts.User'
TEMPLATES = [{
    'BACKEND': 'django.template.backends.django.DjangoTemplates', 'DIRS': [], 'APP_DIRS': True,
    'OPTIONS': {'context_processors': [
        'django.template.context_processors.debug', 'django.template.context_processors.request',
        'django.contrib.auth.context_processors.auth', 'django.contrib.messages.context_processors.messages']},
}]

# ── Database (MySQL in production, SQLite for quick local runs/tests) ──────────
if os.getenv('DB_ENGINE', 'mysql') == 'sqlite':
    DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': BASE_DIR / 'db.sqlite3'}}
else:
    DATABASES = {'default': {
        'ENGINE': 'django.db.backends.mysql',
        'NAME': os.getenv('DB_NAME', 'insureai'), 'USER': os.getenv('DB_USER', 'root'),
        'PASSWORD': os.getenv('DB_PASSWORD', ''), 'HOST': os.getenv('DB_HOST', 'localhost'),
        'PORT': os.getenv('DB_PORT', '3306'),
        'CONN_MAX_AGE': 60, 'CONN_HEALTH_CHECKS': True,          # reuse connections
        'OPTIONS': {'charset': 'utf8mb4', 'init_command': "SET sql_mode='STRICT_TRANS_TABLES'"},
    }}
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# ── Cache (Redis when REDIS_URL is set; also backs DRF throttling) ─────────────
REDIS_URL = os.getenv('REDIS_URL', '')
CACHES = {'default': (
    {'BACKEND': 'django.core.cache.backends.redis.RedisCache', 'LOCATION': REDIS_URL} if REDIS_URL
    else {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'})}

# ── REST framework / JWT ────────────────────────────────────────────────────────
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': ['rest_framework_simplejwt.authentication.JWTAuthentication'],
    'DEFAULT_PERMISSION_CLASSES': ['rest_framework.permissions.IsAuthenticated'],
    'DEFAULT_RENDERER_CLASSES': ['rest_framework.renderers.JSONRenderer'],
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 20,
    'DEFAULT_FILTER_BACKENDS': ['django_filters.rest_framework.DjangoFilterBackend',
                                'rest_framework.filters.SearchFilter', 'rest_framework.filters.OrderingFilter'],
    'DEFAULT_THROTTLE_CLASSES': ['rest_framework.throttling.AnonRateThrottle', 'rest_framework.throttling.UserRateThrottle'],
    'DEFAULT_THROTTLE_RATES': {'anon': '60/min', 'user': '240/min', 'auth': '10/min', 'upload': '30/min'},
}
SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=30), 'REFRESH_TOKEN_LIFETIME': timedelta(days=7),
    'ROTATE_REFRESH_TOKENS': True, 'BLACKLIST_AFTER_ROTATION': True,
}
CORS_ALLOWED_ORIGINS = env_list('CORS_ORIGINS', 'http://localhost:3000')

# ── Files / storage (S3 via django-storages in production; Cloudinary for photo CDN) ──
STATIC_URL, STATIC_ROOT = '/static/', BASE_DIR / 'staticfiles'
MEDIA_URL, MEDIA_ROOT = '/media/', BASE_DIR / 'media'
SERVE_MEDIA = DEBUG or env_bool('SERVE_MEDIA')                  # demo hosting only: use S3 / a CDN for real deployments
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage'},
}
if env_bool('USE_S3'):
    STORAGES['default'] = {'BACKEND': 'storages.backends.s3.S3Storage', 'OPTIONS': {
        'bucket_name': os.getenv('AWS_S3_BUCKET_NAME'), 'region_name': os.getenv('AWS_S3_REGION', 'ap-south-1'),
        'querystring_auth': True, 'querystring_expire': 3600, 'default_acl': None,
        'file_overwrite': False, 'signature_version': 's3v4',
        'object_parameters': {'ServerSideEncryption': 'AES256'}}}
CLOUDINARY_CLOUD_NAME = os.getenv('CLOUDINARY_CLOUD_NAME', '')
CLOUDINARY_API_KEY = os.getenv('CLOUDINARY_API_KEY', '')
CLOUDINARY_API_SECRET = os.getenv('CLOUDINARY_API_SECRET', '')
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
ALLOWED_UPLOAD_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp', '.pdf'}
MAX_DOCUMENTS_PER_CLAIM = 25
FILE_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024      # larger uploads stream to disk

# ── Celery ──────────────────────────────────────────────────────────────────────
CELERY_BROKER_URL = os.getenv('CELERY_BROKER_URL', REDIS_URL or 'redis://localhost:6379/0')
CELERY_TASK_ALWAYS_EAGER = env_bool('CELERY_EAGER', False)
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_TASK_IGNORE_RESULT = True                    # fewer Redis writes
CELERY_TASK_ACKS_LATE = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1               # fair scheduling for long OCR/AI tasks
CELERY_TASK_SOFT_TIME_LIMIT, CELERY_TASK_TIME_LIMIT = 120, 180
CELERY_TASK_DEFAULT_QUEUE = 'default'
CELERY_TASK_ROUTES = {'apps.ocr.*': {'queue': 'ocr'}, 'apps.ai_engine.*': {'queue': 'ai'},
                      'apps.notifications.*': {'queue': 'notify'}, 'apps.payments.*': {'queue': 'payments'}}
CELERY_BEAT_SCHEDULER = 'django_celery_beat.schedulers:DatabaseScheduler'

# ── Business rules (tunable without code changes) ──────────────────────────────
REVIEW_SLA_HOURS = int(os.getenv('REVIEW_SLA_HOURS', 48))
AI_AUTO_APPROVE_MAX_AMOUNT = Decimal(os.getenv('AI_AUTO_APPROVE_MAX_AMOUNT', '15000'))
AI_AUTO_APPROVE_MIN_CONFIDENCE = float(os.getenv('AI_AUTO_APPROVE_MIN_CONFIDENCE', '0.83'))
AI_HIGH_FRAUD_SCORE, AI_MEDIUM_FRAUD_SCORE = 60, 28
OPENAI_API_KEY = os.getenv('OPENAI_API_KEY', '')
OPENAI_TIMEOUT = int(os.getenv('OPENAI_TIMEOUT', 30))
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY', '')
GEMINI_MODEL = os.getenv('GEMINI_MODEL', 'gemini-3.8-flash')      # pick a Flash model that is free for your account in Google AI Studio
GEMINI_MODELS = os.getenv('GEMINI_MODELS', '')                 # optional comma list, tried in order; empty = GEMINI_MODEL then two backups
VISION_TOTAL_SECONDS = int(os.getenv('VISION_TOTAL_SECONDS', 40))   # hard limit for the whole vision step, so Submit never hangs
VISION_PROVIDER = os.getenv('VISION_PROVIDER', 'auto')            # auto (Gemini if its key is set, else OpenAI) | gemini | openai | none
PAYOUT_GATEWAY = os.getenv('PAYOUT_GATEWAY', 'simulated')           # simulated | razorpayx
RAZORPAY_KEY_ID = os.getenv('RAZORPAY_KEY_ID', '')
RAZORPAY_KEY_SECRET = os.getenv('RAZORPAY_KEY_SECRET', '')
RAZORPAY_WEBHOOK_SECRET = os.getenv('RAZORPAY_WEBHOOK_SECRET', '')
RAZORPAYX_ACCOUNT_NUMBER = os.getenv('RAZORPAYX_ACCOUNT_NUMBER', '')

# ── Email ───────────────────────────────────────────────────────────────────────
EMAIL_BACKEND = os.getenv('EMAIL_BACKEND') or ('django.core.mail.backends.console.EmailBackend' if DEBUG
                                               else 'django.core.mail.backends.smtp.EmailBackend')
EMAIL_HOST, EMAIL_PORT, EMAIL_USE_TLS = 'smtp.sendgrid.net', 587, True
EMAIL_HOST_USER, EMAIL_HOST_PASSWORD = 'apikey', os.getenv('SENDGRID_API_KEY', '')
DEFAULT_FROM_EMAIL = os.getenv('FROM_EMAIL', 'noreply@insureai.example')

# ── Security (enable SECURE_SSL_REDIRECT behind HTTPS in production) ───────────
if not DEBUG:
    SECURE_SSL_REDIRECT = env_bool('SECURE_SSL_REDIRECT', False)
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_CONTENT_TYPE_NOSNIFF = True

LANGUAGE_CODE, TIME_ZONE, USE_I18N, USE_TZ = 'en-us', 'Asia/Kolkata', True, True
LOGGING = {
    'version': 1, 'disable_existing_loggers': False,
    'formatters': {'std': {'format': '%(asctime)s %(levelname)s %(name)s: %(message)s'}},
    'handlers': {'console': {'class': 'logging.StreamHandler', 'formatter': 'std'}},
    'loggers': {'apps': {'handlers': ['console'], 'level': os.getenv('LOG_LEVEL', 'INFO')}},
}