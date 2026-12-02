from django.urls import path

from .views import PersonalLeaderboardView, ScoringRulesView

urlpatterns = [
    path("scoring-rules", ScoringRulesView.as_view(), name="v1-scoring-rules"),
    path("scoring-rules/", ScoringRulesView.as_view()),
    # Personal boards (Phase 4.3). Unknown scope/period is a v1 404 in the view.
    path(
        "leaderboards/<slug:scope>/<slug:period>",
        PersonalLeaderboardView.as_view(),
        name="v1-leaderboard",
    ),
    path("leaderboards/<slug:scope>/<slug:period>/", PersonalLeaderboardView.as_view()),
]


from .views import CollectiveLeaderboardView, CollectivePreviewView, ContributionCategoriesView

urlpatterns += [
    path("contribution-categories", ContributionCategoriesView.as_view(), name="v1-contribution-categories"),
    path("contribution-categories/", ContributionCategoriesView.as_view()),
    path("collective-leaderboards/<slug:scope>/<slug:period>", CollectiveLeaderboardView.as_view(), name="v1-collective-board"),
    path("collective-leaderboards/<slug:scope>/<slug:period>/", CollectiveLeaderboardView.as_view()),
    path("collective-previews/<slug:scope>/<slug:period>", CollectivePreviewView.as_view(), name="v1-collective-preview"),
    path("collective-previews/<slug:scope>/<slug:period>/", CollectivePreviewView.as_view()),
]

from .activity_views import ActivityVerifyView, ActivityReviewView, CollectiveArchiveCorrectionView
urlpatterns += [
    path("collective/activities/verify", ActivityVerifyView.as_view()),
    path("collective/activities/<int:pk>/review", ActivityReviewView.as_view()),
    path("collective/archives/<int:pk>/correct", CollectiveArchiveCorrectionView.as_view()),
]

from .activity_views import CollectiveMembershipCorrectionView
urlpatterns += [path("collective/memberships/<int:pk>/correct", CollectiveMembershipCorrectionView.as_view())]
