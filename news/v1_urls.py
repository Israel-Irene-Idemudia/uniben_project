from django.urls import path
from .v1_views import NewsListView, NewsDetailView, FeedView, FeedInteractionView
from .moderation_views import ReportView, ReportQueueView, ModerationView, AppealView, AppealDecisionView
from .moderation_views import QuarantineQueueView, QuarantineReviewView
from .communities import CommunityView, CommunityActivityView

urlpatterns = []
for suffix in ("", "/"):
    urlpatterns += [path("news"+suffix, NewsListView.as_view()), path("news/<int:pk>"+suffix, NewsDetailView.as_view())]
    urlpatterns += [path("feed"+suffix, FeedView.as_view()), path("feed/<str:key>/interaction"+suffix, FeedInteractionView.as_view())]
    urlpatterns += [path("reports"+suffix, ReportView.as_view()), path("moderation/reports"+suffix, ReportQueueView.as_view()), path("moderation/reports/<int:pk>/action"+suffix, ModerationView.as_view()), path("appeals"+suffix, AppealView.as_view()), path("moderation/appeals/<int:pk>/decision"+suffix, AppealDecisionView.as_view())]
    urlpatterns += [path("moderation/quarantines"+suffix, QuarantineQueueView.as_view()), path("moderation/quarantines/<int:pk>/review"+suffix, QuarantineReviewView.as_view())]
    urlpatterns += [path("communities"+suffix, CommunityView.as_view()), path("communities/<slug:scope>/<int:pk>"+suffix, CommunityActivityView.as_view())]

from .moderation_views import QuarantineReReviewView
urlpatterns += [path("moderation/quarantines/<int:pk>/rereview", QuarantineReReviewView.as_view())]
