from django.urls import path

from .past_questions_views import SessionAnswerView, SessionDetailView, SessionListView, TopicView
from .past_questions_views import PracticeCheckView, PracticeReviewView, SessionSubmitView
from .past_questions_performance import PerformanceView

urlpatterns = []
for suffix in ("", "/"):
    urlpatterns += [
        path("past-questions/topics" + suffix, TopicView.as_view()),
        path("past-questions/sessions" + suffix, SessionListView.as_view()),
        path("past-questions/performance" + suffix, PerformanceView.as_view()),
        path("past-questions/sessions/<uuid:session_id>" + suffix, SessionDetailView.as_view()),
        path("past-questions/sessions/<uuid:session_id>/answers/<int:question_id>" + suffix, SessionAnswerView.as_view()),
        path("past-questions/sessions/<uuid:session_id>/answers/<int:question_id>/check" + suffix, PracticeCheckView.as_view()),
        path("past-questions/sessions/<uuid:session_id>/submit" + suffix, SessionSubmitView.as_view()),
        path("past-questions/sessions/<uuid:session_id>/review" + suffix, PracticeReviewView.as_view()),
    ]

from .tournament_views import (TournamentListView, TournamentDetailView, TournamentEnterView, TournamentSubmitView,
    TournamentStandingsView, TournamentManageView, TournamentEntryReviewView, TournamentAppealView, TournamentAppealDecisionView)
urlpatterns += [
    path("tournaments", TournamentListView.as_view()),
    path("tournaments/<int:pk>", TournamentDetailView.as_view()),
    path("tournaments/<int:pk>/enter", TournamentEnterView.as_view()),
    path("tournaments/<int:pk>/submit", TournamentSubmitView.as_view()),
    path("tournaments/<int:pk>/standings", TournamentStandingsView.as_view()),
    path("tournaments/<int:pk>/manage", TournamentManageView.as_view()),
    path("tournaments/entries/<int:pk>/review", TournamentEntryReviewView.as_view()),
    path("tournaments/<int:pk>/appeals", TournamentAppealView.as_view()),
    path("tournament-appeals/<int:pk>/resolve", TournamentAppealDecisionView.as_view()),
]

from . import theory_views as tv
urlpatterns += [
    path("theory/submissions/<int:pk>", tv.EvidenceView.as_view()),
    path("theory/practice/<uuid:session_id>/answers/<int:question_id>/feedback", tv.FeedbackView.as_view()),
    path("theory/rubrics", tv.RubricView.as_view()),
    path("theory/practice", tv.StartView.as_view()),
    path("theory/practice/<uuid:session_id>/answers/<int:question_id>", tv.ResponseView.as_view()),
    path("theory/practice/<uuid:session_id>/submit", tv.SubmitView.as_view()),
    path("theory/practice/<uuid:session_id>/review", tv.ReviewView.as_view()),
    path("theory/submissions/<int:pk>/grade", tv.GradeView.as_view()),
    path("theory/submissions/<int:pk>/verify", tv.VerifyView.as_view()),
    path("theory/submissions/<int:pk>/appeals", tv.AppealView.as_view()),
    path("theory/submissions/<int:pk>/resolve", tv.ResolutionView.as_view()),
]
