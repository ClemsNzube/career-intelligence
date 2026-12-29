import hashlib
import logging
from smtplib import SMTPException
from datetime import timedelta
from urllib.parse import urlencode

from django.contrib.auth import get_user_model
from django.conf import settings
from django.core import signing
from django.core.mail import send_mail
from django.middleware.csrf import get_token
from django.utils.text import slugify
from google.auth import exceptions as google_auth_exceptions
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken

from .auth_serializers import (
    CurrentUserSerializer,
    EmailLoginSerializer,
    EmailVerificationResendSerializer,
    EmailVerificationSerializer,
    GoogleCredentialSerializer,
    RegistrationSerializer,
)

REFRESH_COOKIE_PATH = '/api/auth/'
EMAIL_VERIFICATION_SALT = 'apps.users.email-verification'
logger = logging.getLogger(__name__)
User = get_user_model()


def _set_refresh_cookie(response, refresh_token):
    lifetime: timedelta = settings.SIMPLE_JWT['REFRESH_TOKEN_LIFETIME']
    response.set_cookie(
        settings.JWT_REFRESH_COOKIE_NAME,
        refresh_token,
        max_age=int(lifetime.total_seconds()),
        httponly=True,
        secure=settings.JWT_REFRESH_COOKIE_SECURE,
        samesite=settings.JWT_REFRESH_COOKIE_SAMESITE,
        path=REFRESH_COOKIE_PATH,
    )


def _clear_refresh_cookie(response):
    response.delete_cookie(
        settings.JWT_REFRESH_COOKIE_NAME,
        path=REFRESH_COOKIE_PATH,
        samesite=settings.JWT_REFRESH_COOKIE_SAMESITE,
    )


def _send_verification_email(user):
    token = signing.dumps(
        {
            'user_id': user.pk,
            'email_hash': hashlib.sha256(user.email.casefold().encode()).hexdigest(),
        },
        salt=EMAIL_VERIFICATION_SALT,
    )
    verification_url = (
        f'{settings.FRONTEND_BASE_URL}/verify-email?'
        f'{urlencode({"token": token})}'
    )
    send_mail(
        'Verify your Career Intelligence email',
        (
            f'Hello {user.first_name or user.username},\n\n'
            'Verify your email address to activate your Career Intelligence account:\n\n'
            f'{verification_url}\n\n'
            'This link expires after the configured verification period. '
            'If you did not create this account, '
            'you can ignore this email.'
        ),
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
        fail_silently=False,
    )


class CsrfTokenAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        responses=inline_serializer(
            name='CsrfTokenResponse',
            fields={'csrf_token': serializers.CharField()},
        ),
        tags=['Authentication'],
    )
    def get(self, request):
        return Response({'csrf_token': get_token(request)})


class RegistrationAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        summary='Register a user account',
        description=(
            'Create an inactive candidate account, validate its password, and '
            'send an email verification link.'
        ),
        request=RegistrationSerializer,
        responses={
            201: inline_serializer(
                name='RegistrationResponse',
                fields={'detail': serializers.CharField()},
            )
        },
        tags=['Authentication'],
    )
    def post(self, request):
        serializer = RegistrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        try:
            _send_verification_email(user)
        except (OSError, SMTPException) as exc:
            logger.warning(
                'Could not send a verification email (%s).',
                exc.__class__.__name__,
            )
            return Response(
                {
                    'detail': (
                        'Your account was created, but the verification email could '
                        'not be sent. Use the resend option to try again.'
                    )
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response(
            {'detail': 'Check your email for a link to verify your account.'},
            status=status.HTTP_201_CREATED,
        )


class EmailVerificationAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        summary='Verify an email address',
        request=EmailVerificationSerializer,
        responses=inline_serializer(
            name='EmailVerificationResponse',
            fields={'detail': serializers.CharField()},
        ),
        tags=['Authentication'],
    )
    def post(self, request):
        serializer = EmailVerificationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            payload = signing.loads(
                serializer.validated_data['token'],
                salt=EMAIL_VERIFICATION_SALT,
                max_age=settings.EMAIL_VERIFICATION_TIMEOUT,
            )
        except signing.BadSignature as exc:
            raise serializers.ValidationError(
                {'token': 'This verification link is invalid or has expired.'}
            ) from exc

        user_id = payload.get('user_id') if isinstance(payload, dict) else None
        email_hash = payload.get('email_hash') if isinstance(payload, dict) else None
        if not isinstance(user_id, int) or not isinstance(email_hash, str):
            raise serializers.ValidationError(
                {'token': 'This verification link is invalid or has expired.'}
            )
        user = User.objects.filter(pk=user_id).first()
        if (
            user is None
            or hashlib.sha256(user.email.casefold().encode()).hexdigest()
            != email_hash
        ):
            raise serializers.ValidationError(
                {'token': 'This verification link is invalid or has expired.'}
            )
        if not user.email_verified:
            user.email_verified = True
            user.is_active = True
            user.save(update_fields=['email_verified', 'is_active'])
            return Response(
                {'detail': 'Your email is verified. You can now sign in.'}
            )
        return Response(
            {'detail': 'Your email is already verified. You can now sign in.'}
        )


class EmailVerificationResendAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        summary='Resend an email verification link',
        request=EmailVerificationResendSerializer,
        responses=inline_serializer(
            name='EmailVerificationResendResponse',
            fields={'detail': serializers.CharField()},
        ),
        tags=['Authentication'],
    )
    def post(self, request):
        serializer = EmailVerificationResendSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = User.objects.filter(
            email__iexact=serializer.validated_data['email'].strip()
        ).first()
        if user is not None and not user.is_active:
            try:
                _send_verification_email(user)
            except (OSError, SMTPException) as exc:
                logger.warning(
                    'Could not resend a verification email (%s).',
                    exc.__class__.__name__,
                )
                return Response(
                    {'detail': 'The verification email could not be sent. Try again later.'},
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                )
        return Response(
            {
                'detail': (
                    'If that email belongs to an unverified account, a new '
                    'verification link is on its way.'
                )
            }
        )


class LoginAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        summary='Log in with email and password',
        description=(
            'Return a short-lived access token and set the refresh token in an '
            'HttpOnly cookie.'
        ),
        request=EmailLoginSerializer,
        responses=inline_serializer(
            name='LoginResponse',
            fields={'access': serializers.CharField()},
        ),
        tags=['Authentication'],
    )
    def post(self, request):
        serializer = EmailLoginSerializer(
            data=request.data,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        tokens = serializer.validated_data
        response = Response({'access': tokens['access']})
        _set_refresh_cookie(response, tokens['refresh'])
        return response


class GoogleLoginAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        summary='Sign in or register with Google',
        description=(
            'Verify a Google ID token and return the application access token. '
            'A refresh token is set in an HttpOnly cookie.'
        ),
        request=GoogleCredentialSerializer,
        responses=inline_serializer(
            name='GoogleLoginResponse',
            fields={'access': serializers.CharField()},
        ),
        tags=['Authentication'],
    )
    def post(self, request):
        if not settings.GOOGLE_OAUTH_CLIENT_ID:
            return Response(
                {'detail': 'Google sign-in is not configured.'},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        serializer = GoogleCredentialSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            claims = id_token.verify_oauth2_token(
                serializer.validated_data['credential'],
                GoogleRequest(),
                audience=settings.GOOGLE_OAUTH_CLIENT_ID,
            )
        except (ValueError, google_auth_exceptions.GoogleAuthError) as exc:
            raise serializers.ValidationError(
                {'credential': 'Google returned an invalid or expired credential.'}
            ) from exc

        email = claims.get('email')
        subject = claims.get('sub')
        if (
            claims.get('email_verified') is not True
            or not isinstance(email, str)
            or not email.strip()
            or not isinstance(subject, str)
            or not subject.strip()
        ):
            raise serializers.ValidationError(
                {'credential': 'Google must provide a verified email address.'}
            )

        user = self._get_or_create_user(claims, email.strip().lower(), subject)
        refresh = RefreshToken.for_user(user)
        response = Response({'access': str(refresh.access_token)})
        _set_refresh_cookie(response, str(refresh))
        return response

    def _get_or_create_user(self, claims, email, subject):
        user = User.objects.filter(google_sub=subject).first()
        if user is None:
            user = User.objects.filter(email__iexact=email).first()
            if user is not None:
                if user.google_sub and user.google_sub != subject:
                    raise serializers.ValidationError(
                        {'credential': 'This account is linked to another Google account.'}
                    )
                user.google_sub = subject
                update_fields = ['google_sub']
                if user.is_active and not user.email_verified:
                    user.email_verified = True
                    update_fields.append('email_verified')
                if not user.first_name and claims.get('given_name'):
                    user.first_name = claims['given_name']
                    update_fields.append('first_name')
                if not user.last_name and claims.get('family_name'):
                    user.last_name = claims['family_name']
                    update_fields.append('last_name')
                user.save(update_fields=update_fields)
        if user is None:
            base_username = slugify(email.partition('@')[0])[:120] or 'candidate'
            username = f'{base_username}-{subject[:8]}'
            suffix = 1
            while User.objects.filter(username=username).exists():
                username = f'{base_username}-{subject[:8]}-{suffix}'
                suffix += 1
            user = User.objects.create_user(
                username=username,
                email=email,
                first_name=claims.get('given_name', ''),
                last_name=claims.get('family_name', ''),
                google_sub=subject,
                email_verified=True,
            )

        if not user.is_active:
            raise serializers.ValidationError(
                {'credential': 'This account is inactive.'}
            )
        return user


class RefreshAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        summary='Refresh the access token',
        description=(
            'Read and rotate the HttpOnly refresh-token cookie; the refresh '
            'token is never returned in the response body.'
        ),
        request=None,
        responses=inline_serializer(
            name='RefreshResponse',
            fields={'access': serializers.CharField()},
        ),
        tags=['Authentication'],
    )
    def post(self, request):
        refresh_token = request.COOKIES.get(settings.JWT_REFRESH_COOKIE_NAME)
        if not refresh_token:
            return Response(
                {'detail': 'Refresh token is missing.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        serializer = TokenRefreshSerializer(data={'refresh': refresh_token})
        serializer.is_valid(raise_exception=True)
        tokens = serializer.validated_data
        response = Response({'access': tokens['access']})
        rotated_refresh = tokens.get('refresh')
        if rotated_refresh:
            _set_refresh_cookie(response, rotated_refresh)
        return response


class LogoutAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(
        summary='Log out',
        description='Revoke the refresh token and clear its HttpOnly cookie.',
        request=None,
        responses={204: OpenApiTypes.NONE},
        tags=['Authentication'],
    )
    def post(self, request):
        refresh_token = request.COOKIES.get(settings.JWT_REFRESH_COOKIE_NAME)
        if refresh_token:
            try:
                RefreshToken(refresh_token).blacklist()
            except TokenError:
                pass

        response = Response(status=status.HTTP_204_NO_CONTENT)
        _clear_refresh_cookie(response)
        return response


class CurrentUserAPIView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        responses=CurrentUserSerializer,
        tags=['Authentication'],
    )
    def get(self, request):
        serializer = CurrentUserSerializer(request.user)
        return Response(serializer.data)
