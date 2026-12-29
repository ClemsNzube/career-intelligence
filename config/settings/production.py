import os

from .base import *

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = False
JWT_REFRESH_COOKIE_SECURE = os.getenv(
    'JWT_REFRESH_COOKIE_SECURE',
    'true',
).lower() == 'true'
CSRF_COOKIE_SECURE = JWT_REFRESH_COOKIE_SECURE
