from django.urls import path
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie

from .health import health_check
from .auth import (
    CurrentUserAPIView,
    CsrfTokenAPIView,
    EmailVerificationAPIView,
    EmailVerificationResendAPIView,
    GoogleLoginAPIView,
    LoginAPIView,
    LogoutAPIView,
    RefreshAPIView,
    RegistrationAPIView,
)
from .cv_views import (
    CandidateSuggestionApproveAPIView,
    CandidateSuggestionDetailAPIView,
    CandidateSuggestionRejectAPIView,
    CVDocumentApproveAPIView,
    CVDocumentDetailAPIView,
    CVDocumentDownloadAPIView,
    CVDocumentListCreateAPIView,
    CVDocumentSuggestionListAPIView,
)
from .onboarding import (
    OnboardingCVDocumentAPIView,
    OnboardingCVDraftAPIView,
    OnboardingCompleteAPIView,
    OnboardingDraftAPIView,
    OnboardingInterviewAPIView,
    OnboardingIntakeAPIView,
    OnboardingSessionAPIView,
)
from .views import (
    AchievementDetailAPIView,
    AchievementListCreateAPIView,
    CareerPreferencesDetailAPIView,
    CareerPreferencesListCreateAPIView,
    CareerProfileDetailAPIView,
    CareerProfileListCreateAPIView,
    CareerProfileSkillSuggestionsAPIView,
    CertificationDetailAPIView,
    CertificationListCreateAPIView,
    EducationDetailAPIView,
    EducationListCreateAPIView,
    ExperienceDetailAPIView,
    ExperienceListCreateAPIView,
    ProjectDetailAPIView,
    ProjectListCreateAPIView,
)


def csrf_protected_api_view(view):
    protected_view = csrf_protect(view)

    def wrapped_view(request, *args, **kwargs):
        return protected_view(request, *args, **kwargs)

    wrapped_view.cls = view.cls
    wrapped_view.initkwargs = view.initkwargs
    return wrapped_view


urlpatterns = [
    path('health/', health_check, name='health_check'),
    path('auth/csrf/', ensure_csrf_cookie(CsrfTokenAPIView.as_view()), name='auth-csrf'),
    path('auth/register/', csrf_protected_api_view(RegistrationAPIView.as_view()), name='auth-register'),
    path('auth/verify-email/', csrf_protected_api_view(EmailVerificationAPIView.as_view()), name='auth-verify-email'),
    path('auth/resend-verification/', csrf_protected_api_view(EmailVerificationResendAPIView.as_view()), name='auth-resend-verification'),
    path('auth/login/', csrf_protected_api_view(LoginAPIView.as_view()), name='auth-login'),
    path('auth/google/', csrf_protected_api_view(GoogleLoginAPIView.as_view()), name='auth-google'),
    path('auth/refresh/', csrf_protected_api_view(RefreshAPIView.as_view()), name='auth-refresh'),
    path('auth/logout/', csrf_protected_api_view(LogoutAPIView.as_view()), name='auth-logout'),
    path('auth/me/', CurrentUserAPIView.as_view(), name='auth-me'),
    path('cvs/', CVDocumentListCreateAPIView.as_view(), name='cv-list'),
    path('cvs/<int:pk>/download/', CVDocumentDownloadAPIView.as_view(), name='cv-download'),
    path('cvs/<int:pk>/approve/', CVDocumentApproveAPIView.as_view(), name='cv-approve'),
    path('cvs/<int:pk>/suggestions/', CVDocumentSuggestionListAPIView.as_view(), name='cv-suggestion-list'),
    path('cvs/<int:pk>/', CVDocumentDetailAPIView.as_view(), name='cv-detail'),
    path('onboarding/', OnboardingSessionAPIView.as_view(), name='onboarding-session'),
    path('onboarding/interview/', OnboardingInterviewAPIView.as_view(), name='onboarding-interview'),
    path('onboarding/intake/', OnboardingIntakeAPIView.as_view(), name='onboarding-intake'),
    path('onboarding/cv-draft/', OnboardingCVDraftAPIView.as_view(), name='onboarding-cv-draft'),
    path('onboarding/cv-document/', OnboardingCVDocumentAPIView.as_view(), name='onboarding-cv-document'),
    path('onboarding/draft/', OnboardingDraftAPIView.as_view(), name='onboarding-draft'),
    path('onboarding/complete/', OnboardingCompleteAPIView.as_view(), name='onboarding-complete'),
    path('candidate-suggestions/<int:pk>/', CandidateSuggestionDetailAPIView.as_view(), name='candidate-suggestion-detail'),
    path('candidate-suggestions/<int:pk>/approve/', CandidateSuggestionApproveAPIView.as_view(), name='candidate-suggestion-approve'),
    path('candidate-suggestions/<int:pk>/reject/', CandidateSuggestionRejectAPIView.as_view(), name='candidate-suggestion-reject'),
    path('profiles/', CareerProfileListCreateAPIView.as_view(), name='profile-list'),
    path('profiles/<int:pk>/skill-suggestions/', CareerProfileSkillSuggestionsAPIView.as_view(), name='profile-skill-suggestions'),
    path('profiles/<int:pk>/', CareerProfileDetailAPIView.as_view(), name='profile-detail'),
    path('preferences/', CareerPreferencesListCreateAPIView.as_view(), name='career-preferences-list'),
    path('preferences/<int:pk>/', CareerPreferencesDetailAPIView.as_view(), name='career-preferences-detail'),
    path('education/', EducationListCreateAPIView.as_view(), name='education-list'),
    path('education/<int:pk>/', EducationDetailAPIView.as_view(), name='education-detail'),
    path('experience/', ExperienceListCreateAPIView.as_view(), name='experience-list'),
    path('experience/<int:pk>/', ExperienceDetailAPIView.as_view(), name='experience-detail'),
    path('certifications/', CertificationListCreateAPIView.as_view(), name='certification-list'),
    path('certifications/<int:pk>/', CertificationDetailAPIView.as_view(), name='certification-detail'),
    path('projects/', ProjectListCreateAPIView.as_view(), name='project-list'),
    path('projects/<int:pk>/', ProjectDetailAPIView.as_view(), name='project-detail'),
    path('achievements/', AchievementListCreateAPIView.as_view(), name='achievement-list'),
    path('achievements/<int:pk>/', AchievementDetailAPIView.as_view(), name='achievement-detail'),
]
