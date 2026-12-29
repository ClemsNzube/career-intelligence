import re
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

User = get_user_model()


@override_settings(
    MAILERS={
        'default': {
            'BACKEND': 'django.core.mail.backends.locmem.EmailBackend',
        }
    }
)
class AuthenticationAPITests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='alex',
            email='alex@example.com',
            password='SecurePassword123!',
            first_name='Alex',
            email_verified=True,
        )

    def test_registration_creates_inactive_user_and_sends_verification_email(self):
        response = self.client.post(
            reverse('auth-register'),
            {
                'username': 'new-candidate',
                'email': 'new@example.com',
                'password': 'AnotherSecurePass123!',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIn('verify your account', response.data['detail'].lower())
        self.assertNotIn('password', response.data)
        user = User.objects.get(username='new-candidate')
        self.assertFalse(user.is_active)
        self.assertFalse(user.email_verified)
        self.assertTrue(user.check_password('AnotherSecurePass123!'))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['new@example.com'])
        verification_url = re.search(r'http://\S+', mail.outbox[0].body).group()
        self.assertEqual(
            urlparse(verification_url).path,
            '/verify-email',
        )
        self.assertIn(
            'token',
            parse_qs(urlparse(verification_url).query),
        )

    def test_email_verification_activates_account_and_allows_login(self):
        registration = self.client.post(
            reverse('auth-register'),
            {
                'username': 'new-candidate',
                'email': 'new@example.com',
                'password': 'AnotherSecurePass123!',
            },
            format='json',
        )
        blocked_login = self.client.post(
            reverse('auth-login'),
            {'email': 'new@example.com', 'password': 'AnotherSecurePass123!'},
            format='json',
        )
        verification_url = re.search(r'http://\S+', mail.outbox[0].body).group()
        token = parse_qs(urlparse(verification_url).query)['token'][0]

        response = self.client.post(
            reverse('auth-verify-email'),
            {'token': token},
            format='json',
        )
        login = self.client.post(
            reverse('auth-login'),
            {'email': 'new@example.com', 'password': 'AnotherSecurePass123!'},
            format='json',
        )

        self.assertEqual(registration.status_code, status.HTTP_201_CREATED)
        self.assertEqual(blocked_login.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        verified_user = User.objects.get(email='new@example.com')
        self.assertTrue(verified_user.is_active)
        self.assertTrue(verified_user.email_verified)
        self.assertEqual(login.status_code, status.HTTP_200_OK)
        self.assertIn('access', login.data)

    def test_old_verification_link_does_not_reactivate_a_verified_disabled_user(self):
        self.client.post(
            reverse('auth-register'),
            {
                'username': 'new-candidate',
                'email': 'new@example.com',
                'password': 'AnotherSecurePass123!',
            },
            format='json',
        )
        verification_url = re.search(r'http://\S+', mail.outbox[0].body).group()
        token = parse_qs(urlparse(verification_url).query)['token'][0]
        user = User.objects.get(email='new@example.com')
        user.email_verified = True
        user.save(update_fields=['email_verified'])

        response = self.client.post(
            reverse('auth-verify-email'),
            {'token': token},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(User.objects.get(pk=user.pk).is_active)

    def test_email_verification_rejects_invalid_token(self):
        response = self.client.post(
            reverse('auth-verify-email'),
            {'token': 'invalid-token'},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_registration_rejects_password_shorter_than_twelve_characters(self):
        response = self.client.post(
            reverse('auth-register'),
            {
                'username': 'new-candidate',
                'email': 'new@example.com',
                'password': 'Short123!',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(User.objects.filter(email='new@example.com').exists())

    def test_registration_rejects_a_numeric_only_password(self):
        response = self.client.post(
            reverse('auth-register'),
            {
                'username': 'new-candidate',
                'email': 'new@example.com',
                'password': '123456789012',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(User.objects.filter(email='new@example.com').exists())

    def test_resend_verification_sends_link_for_pending_account(self):
        pending_user = User.objects.create_user(
            username='pending',
            email='pending@example.com',
            password='AnotherSecurePass123!',
            is_active=False,
        )

        response = self.client.post(
            reverse('auth-resend-verification'),
            {'email': pending_user.email},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('If that email belongs', response.data['detail'])
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [pending_user.email])

    def test_registration_rejects_case_insensitive_duplicate_email(self):
        response = self.client.post(
            reverse('auth-register'),
            {
                'username': 'other',
                'email': 'ALEX@example.com',
                'password': 'AnotherSecurePass123!',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(User.objects.count(), 1)

    def test_login_returns_access_token_and_httponly_refresh_cookie(self):
        response = self.client.post(
            reverse('auth-login'),
            {'email': 'ALEX@example.com', 'password': 'SecurePassword123!'},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('access', response.data)
        self.assertNotIn('refresh', response.data)
        refresh_cookie = response.cookies['career_intelligence_refresh']
        self.assertTrue(refresh_cookie['httponly'])
        self.assertEqual(refresh_cookie['path'], '/api/auth/')

        self.client.credentials(
            HTTP_AUTHORIZATION=f"Bearer {response.data['access']}"
        )
        me_response = self.client.get(reverse('auth-me'))
        self.assertEqual(me_response.status_code, status.HTTP_200_OK)
        self.assertEqual(me_response.data['email'], self.user.email)

    def test_refresh_rotates_cookie_and_logout_blacklists_latest_token(self):
        login_response = self.client.post(
            reverse('auth-login'),
            {'email': 'alex@example.com', 'password': 'SecurePassword123!'},
            format='json',
        )
        old_refresh = login_response.cookies['career_intelligence_refresh'].value
        self.client.cookies['career_intelligence_refresh'] = old_refresh

        refresh_response = self.client.post(
            reverse('auth-refresh'),
            {},
            format='json',
        )

        self.assertEqual(refresh_response.status_code, status.HTTP_200_OK)
        self.assertIn('access', refresh_response.data)
        new_refresh = refresh_response.cookies['career_intelligence_refresh'].value
        self.assertNotEqual(old_refresh, new_refresh)
        with self.assertRaises(TokenError):
            RefreshToken(old_refresh)

        self.client.cookies['career_intelligence_refresh'] = new_refresh
        logout_response = self.client.post(reverse('auth-logout'), {}, format='json')
        self.assertEqual(logout_response.status_code, status.HTTP_204_NO_CONTENT)
        with self.assertRaises(TokenError):
            RefreshToken(new_refresh)

    def test_logout_clears_an_invalid_refresh_cookie(self):
        self.client.cookies['career_intelligence_refresh'] = 'not-a-valid-token'

        response = self.client.post(reverse('auth-logout'), {}, format='json')

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(
            response.cookies['career_intelligence_refresh']['max-age'],
            0,
        )

    def test_current_user_requires_a_valid_access_token(self):
        response = self.client.get(reverse('auth-me'))

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_authentication_cookie_endpoints_require_a_csrf_token(self):
        csrf_client = APIClient(enforce_csrf_checks=True)
        url = reverse('auth-login')
        credentials = {'email': 'alex@example.com', 'password': 'SecurePassword123!'}

        rejected = csrf_client.post(url, credentials, format='json')
        self.assertEqual(rejected.status_code, status.HTTP_403_FORBIDDEN)

        csrf_response = csrf_client.get(reverse('auth-csrf'))
        self.assertEqual(csrf_response.status_code, status.HTTP_200_OK)
        accepted = csrf_client.post(
            url,
            credentials,
            format='json',
            HTTP_X_CSRFTOKEN=csrf_response.data['csrf_token'],
            HTTP_ORIGIN='http://localhost:3000',
        )
        self.assertEqual(accepted.status_code, status.HTTP_200_OK)

    def test_frontend_origin_can_make_credentialed_auth_requests(self):
        response = self.client.options(
            reverse('auth-login'),
            HTTP_ORIGIN='http://localhost:3000',
            HTTP_ACCESS_CONTROL_REQUEST_METHOD='POST',
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS='content-type,x-csrftoken',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response['Access-Control-Allow-Origin'],
            'http://localhost:3000',
        )
        self.assertEqual(response['Access-Control-Allow-Credentials'], 'true')

    @override_settings(GOOGLE_OAUTH_CLIENT_ID='google-web-client-id')
    @patch('apps.users.api.auth.id_token.verify_oauth2_token')
    def test_google_sign_in_creates_account_and_sets_refresh_cookie(
        self,
        verify_token,
    ):
        verify_token.return_value = {
            'email': 'new.candidate@example.com',
            'email_verified': True,
            'sub': 'google-user-123',
            'given_name': 'New',
            'family_name': 'Candidate',
        }

        response = self.client.post(
            reverse('auth-google'),
            {'credential': 'signed-google-id-token'},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('access', response.data)
        self.assertNotIn('refresh', response.data)
        verify_token.assert_called_once()
        self.assertEqual(
            verify_token.call_args.kwargs['audience'],
            'google-web-client-id',
        )
        user = User.objects.get(email='new.candidate@example.com')
        self.assertEqual(user.google_sub, 'google-user-123')
        self.assertEqual(user.first_name, 'New')
        self.assertFalse(user.has_usable_password())
        self.assertTrue(
            response.cookies['career_intelligence_refresh']['httponly']
        )

    @override_settings(GOOGLE_OAUTH_CLIENT_ID='google-web-client-id')
    @patch('apps.users.api.auth.id_token.verify_oauth2_token')
    def test_google_sign_in_links_verified_email_to_existing_account(
        self,
        verify_token,
    ):
        verify_token.return_value = {
            'email': self.user.email,
            'email_verified': True,
            'sub': 'google-existing-user',
            'given_name': 'Alex',
        }

        response = self.client.post(
            reverse('auth-google'),
            {'credential': 'signed-google-id-token'},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(User.objects.count(), 1)
        self.user.refresh_from_db()
        self.assertEqual(self.user.google_sub, 'google-existing-user')
        self.assertTrue(self.user.check_password('SecurePassword123!'))

        repeat_response = self.client.post(
            reverse('auth-google'),
            {'credential': 'signed-google-id-token'},
            format='json',
        )
        self.assertEqual(repeat_response.status_code, status.HTTP_200_OK)
        self.assertEqual(User.objects.count(), 1)

    @override_settings(GOOGLE_OAUTH_CLIENT_ID='google-web-client-id')
    @patch('apps.users.api.auth.id_token.verify_oauth2_token')
    def test_google_sign_in_rejects_unverified_email(self, verify_token):
        verify_token.return_value = {
            'email': 'unverified@example.com',
            'email_verified': False,
            'sub': 'google-unverified-user',
        }

        response = self.client.post(
            reverse('auth-google'),
            {'credential': 'signed-google-id-token'},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(User.objects.count(), 1)

    @override_settings(GOOGLE_OAUTH_CLIENT_ID='google-web-client-id')
    @patch(
        'apps.users.api.auth.id_token.verify_oauth2_token',
        side_effect=ValueError('invalid token'),
    )
    def test_google_sign_in_rejects_invalid_token(self, verify_token):
        response = self.client.post(
            reverse('auth-google'),
            {'credential': 'not-a-google-token'},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(User.objects.count(), 1)

    @override_settings(GOOGLE_OAUTH_CLIENT_ID='')
    @patch('apps.users.api.auth.id_token.verify_oauth2_token')
    def test_google_sign_in_requires_oauth_client_configuration(
        self,
        verify_token,
    ):
        response = self.client.post(
            reverse('auth-google'),
            {'credential': 'signed-google-id-token'},
            format='json',
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_503_SERVICE_UNAVAILABLE,
        )
        verify_token.assert_not_called()

    @override_settings(GOOGLE_OAUTH_CLIENT_ID='google-web-client-id')
    @patch('apps.users.api.auth.id_token.verify_oauth2_token')
    def test_google_sign_in_requires_csrf_token(self, verify_token):
        client = APIClient(enforce_csrf_checks=True)

        response = client.post(
            reverse('auth-google'),
            {'credential': 'signed-google-id-token'},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        verify_token.assert_not_called()
