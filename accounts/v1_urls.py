from django.urls import path

from accounts.v1_account_views import MeExportView
from accounts.social_views import VisibilityView, RelationshipView, FriendsView, StudentProfileView
from accounts.v1_views import (
    DepartmentChangeView,
    MeProgressView,
    MeView,
    WorldHandoffCreateView,
    WorldHandoffExchangeView,
)

from accounts.verification_views import (VerificationStatusView, VerificationEmailView, VerificationConfirmView, VerificationReviewView, StudentRewardClaimView)

urlpatterns = [
    path("me/verification", VerificationStatusView.as_view()),
    path("me/verification/email", VerificationEmailView.as_view()),
    path("me/verification/confirm", VerificationConfirmView.as_view()),
    path("students/<int:pk>/verification", VerificationReviewView.as_view()),
    path("me/rewards/check-in", StudentRewardClaimView.as_view()),
    path("me/visibility", VisibilityView.as_view(), name="v1-visibility"),
    path("me/friends", FriendsView.as_view(), name="v1-friends"),
    path("students/<int:pk>/relationship", RelationshipView.as_view(), name="v1-relationship"),
    path("students/<int:pk>", StudentProfileView.as_view(), name="v1-student-profile"),
    path("me", MeView.as_view(), name="v1-me"),
    path("me/", MeView.as_view()),
    path("me/progress", MeProgressView.as_view(), name="v1-me-progress"),
    path("me/progress/", MeProgressView.as_view()),
    path("me/export", MeExportView.as_view(), name="v1-me-export"),
    path("me/export/", MeExportView.as_view()),
    path("me/department-change", DepartmentChangeView.as_view(), name="v1-department-change"),
    path("me/department-change/", DepartmentChangeView.as_view()),
    path("auth/world-handoff", WorldHandoffCreateView.as_view(), name="v1-world-handoff"),
    path("auth/world-handoff/", WorldHandoffCreateView.as_view()),
    path("auth/world-handoff/exchange", WorldHandoffExchangeView.as_view(), name="v1-world-handoff-exchange"),
    path("auth/world-handoff/exchange/", WorldHandoffExchangeView.as_view()),
]
