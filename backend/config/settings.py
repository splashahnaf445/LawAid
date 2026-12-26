import os
from pathlib import Path
from datetime import timedelta
import dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Load .env file
dotenv.load_dotenv(os.path.join(BASE_DIR, '.env'))
dotenv.load_dotenv(os.path.join(BASE_DIR.parent, '.env'))

DEBUG = os.getenv('DEBUG', 'True').lower() in ('true', '1', 't')
SECRET_KEY = os.getenv('SECRET_KEY') or ('django-insecure-lawaid-dev-key-2026' if DEBUG else None)
if not SECRET_KEY:
    from django.core.exceptions import ImproperlyConfigured
    raise ImproperlyConfigured('SECRET_KEY must be set when DEBUG is off.')
ALLOWED_HOSTS = [h.strip() for h in os.getenv('ALLOWED_HOSTS', '*').split(',') if h.strip()]

# Modular Django apps for LawAid
INSTALLED_APPS = [
    'daphne',  # SYS-32: must stay first, so runserver also serves WebSockets
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # Third party packages
    'rest_framework',
    'rest_framework_simplejwt',
    'corsheaders',
    'channels',

    # Core & modular domain apps
    'core.apps.CoreConfig',
    'accounts.apps.AccountsConfig',
    'lawyers.apps.LawyersConfig',
    'appointments.apps.AppointmentsConfig',
    'cases.apps.CasesConfig',
    'messaging.apps.MessagingConfig',
    'payments.apps.PaymentsConfig',
    'reviews.apps.ReviewsConfig',
    'ai_assistant.apps.AiAssistantConfig',
    'notifications.apps.NotificationsConfig',
    'platform.apps.PlatformConfig',
]

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [os.path.join(BASE_DIR, 'templates')],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'
ASGI_APPLICATION = 'config.asgi.application'

# Real-time chat (SYS-32). Without REDIS_URL messages are passed on in memory, which only
# works when a single server process runs (development / demo).
REDIS_URL = os.getenv('REDIS_URL', '')
if REDIS_URL:
    CHANNEL_LAYERS = {'default': {
        'BACKEND': 'channels_redis.core.RedisChannelLayer',
        'CONFIG': {'hosts': [REDIS_URL]},
    }}
else:
    CHANNEL_LAYERS = {'default': {'BACKEND': 'channels.layers.InMemoryChannelLayer'}}

# Database configuration:
# Uses PostgreSQL with schema 'lawaid' when configured, or SQLite fallback for local test execution
DATABASE_URL = os.getenv('DATABASE_URL', '')
if DATABASE_URL.startswith('postgres://') or DATABASE_URL.startswith('postgresql://'):
    import urllib.parse
    url = urllib.parse.urlparse(DATABASE_URL)
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': url.path[1:],
            'USER': url.username,
            'PASSWORD': url.password,
            'HOST': url.hostname,
            'PORT': url.port or 5432,
            'OPTIONS': {
                'options': '-c search_path=lawaid,public'
            }
        }
    }
elif os.environ.get('DB_NAME'):
    # Saker (SYS-19, settings_append.py): separate DB_* variables instead of DATABASE_URL.
    DATABASES = {'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': os.environ.get('DB_NAME', 'lawaid'),
        'USER': os.environ.get('DB_USER', 'postgres'),
        'PASSWORD': os.environ.get('DB_PASSWORD', ''),
        'HOST': os.environ.get('DB_HOST', 'localhost'),
        'PORT': os.environ.get('DB_PORT', '5432'),
        'OPTIONS': {'options': '-c search_path=lawaid,public'},
    }}
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }

# Custom User Model
AUTH_USER_MODEL = 'accounts.User'
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",   # new passwords
    "django.contrib.auth.hashers.BCryptPasswordHasher",   # seed.sql hashes (needs: pip install bcrypt)
]

# Custom Test Runner (handles raw SQL schema & unmanaged models)
TEST_RUNNER = 'config.test_runner.LawAidTestRunner'

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 8}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
    {'NAME': 'accounts.validators.PasswordComplexityValidator'},
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Dhaka'
USE_I18N = True
USE_TZ = True

STATIC_URL = 'static/'
STATIC_ROOT = os.path.join(BASE_DIR, 'staticfiles')

MEDIA_URL = 'media/'
MEDIA_ROOT = os.path.join(BASE_DIR, 'media')

# Encrypted verification documents storage (NFR-4)
ENCRYPTED_DOCUMENTS_DIR = os.path.join(BASE_DIR, 'storage', 'encrypted_documents')
os.makedirs(ENCRYPTED_DOCUMENTS_DIR, exist_ok=True)

# Encrypted chat attachments (SYS-32). Private folder: no URL serves it.
CHAT_ATTACHMENTS_DIR = os.getenv('CHAT_ATTACHMENTS_DIR') or os.path.join(BASE_DIR, 'storage', 'chat_attachments')
CHAT_ATTACHMENT_MAX_MB = int(os.getenv('CHAT_ATTACHMENT_MAX_MB') or 10)

# Master encryption key
# The old default key was published in the repo, so anyone could decrypt the NID / Bar
# certificate uploads. Generate your own: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
DOCUMENT_ENCRYPTION_KEY = os.getenv('DOCUMENT_ENCRYPTION_KEY')
if not DOCUMENT_ENCRYPTION_KEY:
    if DEBUG:
        DOCUMENT_ENCRYPTION_KEY = 'c1nwgexw36iltaDC_aCA64MHK2AkBmvxoJK0YdQ4GZY='  # dev only
    else:
        from django.core.exceptions import ImproperlyConfigured
        raise ImproperlyConfigured('DOCUMENT_ENCRYPTION_KEY must be set when DEBUG is off.')

# Case documents (SYS-36): private folder for the encrypted files, never served as static/media.
CASE_DOCUMENTS_DIR = os.getenv('CASE_DOCUMENTS_DIR') or os.path.join(BASE_DIR, 'storage', 'case_documents')
CASE_DOCUMENT_MAX_MB = int(os.getenv('CASE_DOCUMENT_MAX_MB') or 10)

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'


JWT_SIGNING_KEY = os.environ.get("JWT_SIGNING_KEY", SECRET_KEY)
JWT_ISSUER = "lawaid"
JWT_ACCESS_LIFETIME = timedelta(minutes=15)
JWT_REFRESH_LIFETIME = timedelta(days=7)
JWT_REFRESH_LIFETIME_SESSION = timedelta(days=1)
JWT_REFRESH_REUSE_GRACE = timedelta(seconds=10)
JWT_REFRESH_COOKIE = "lawaid_refresh"
JWT_REFRESH_COOKIE_PATH = "/api/auth/"
JWT_COOKIE_SECURE = not DEBUG
JWT_COOKIE_SAMESITE = "Strict"

# DRF configuration
REST_FRAMEWORK = {
    
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'accounts.authentication.JWTAuthentication',
        'rest_framework_simplejwt.authentication.JWTAuthentication',
        'rest_framework.authentication.SessionAuthentication',
        'rest_framework.authentication.BasicAuthentication',
    ),

    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated',
    ),
    'DEFAULT_RENDERER_CLASSES': (
        'rest_framework.renderers.JSONRenderer',
    ),
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 10,
    'DEFAULT_THROTTLE_RATES': {

        'register': os.getenv('REGISTER_THROTTLE_RATE', '20/hour'),
        # Saker (SYS-19)
        'login': '10/min',
        'refresh': '60/min',
    },

}

SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=60),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=7),
    'AUTH_HEADER_TYPES': ('Bearer',),
}


CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.environ.get(
        'CORS_ALLOWED_ORIGINS',
        os.environ.get('CORS_ORIGINS', 'http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000'),
    ).split(',')
    if origin.strip()
]
CORS_ALLOW_CREDENTIALS = True
CORS_EXPOSE_HEADERS = ["Retry-After"]

EMAIL_BACKEND = os.getenv(
    'EMAIL_BACKEND',
    'django.core.mail.backends.console.EmailBackend',
)
EMAIL_HOST          = os.getenv('SMTP_HOST', 'smtp.gmail.com')
EMAIL_PORT          = int(os.getenv('SMTP_PORT', '587'))
EMAIL_USE_TLS       = os.getenv('SMTP_USE_TLS', 'True').lower() in ('true', '1', 't')
EMAIL_HOST_USER     = os.getenv('SMTP_USER', '')
EMAIL_HOST_PASSWORD = os.getenv('SMTP_PASSWORD', '')
DEFAULT_FROM_EMAIL  = os.getenv('DEFAULT_FROM_EMAIL', 'noreply@lawaid.local')

FRONTEND_URL = os.getenv('FRONTEND_URL', 'http://localhost:3000')

# How long a password-reset token stays valid (minutes).
PASSWORD_RESET_TOKEN_EXPIRY_MINUTES = int(
    os.getenv('PASSWORD_RESET_TOKEN_EXPIRY_MINUTES', '30')
)
