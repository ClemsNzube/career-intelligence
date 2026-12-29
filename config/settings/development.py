import os

from .base import *

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = True
smtp_backend = 'django.core.mail.backends.smtp.EmailBackend'
email_backend = os.getenv('EMAIL_BACKEND')
if email_backend is None:
    email_backend = (
        smtp_backend
        if os.getenv('EMAIL_HOST_USER') and os.getenv('EMAIL_HOST_PASSWORD')
        else 'django.core.mail.backends.console.EmailBackend'
    )
email_options = {}
if email_backend == smtp_backend:
    email_options = {
        **MAILERS['default']['OPTIONS'],
        'host': os.getenv('EMAIL_HOST', 'smtp.gmail.com'),
        'port': int(os.getenv('EMAIL_PORT', '587')),
        'use_tls': os.getenv('EMAIL_USE_TLS', 'true').lower() == 'true',
        'use_ssl': os.getenv('EMAIL_USE_SSL', 'false').lower() == 'true',
    }
MAILERS = {
    'default': {
        'BACKEND': email_backend,
        'OPTIONS': email_options,
    },
}
JWT_REFRESH_COOKIE_SECURE = os.getenv(
    'JWT_REFRESH_COOKIE_SECURE',
    'false',
).lower() == 'true'
CSRF_COOKIE_SECURE = JWT_REFRESH_COOKIE_SECURE

