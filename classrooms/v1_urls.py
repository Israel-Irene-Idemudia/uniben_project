from django.urls import path
from . import views as v
from .course_views import RoomCoursesView

urlpatterns = [
    path("classrooms/<int:pk>/courses", RoomCoursesView.as_view()),
    path("classrooms", v.RoomListView.as_view()),
    path("classrooms/<int:pk>", v.RoomDetailView.as_view()),
    path("classrooms/<int:pk>/join", v.RoomJoinView.as_view()),
    path("classrooms/<int:pk>/manage", v.RoomManageView.as_view()),
    path("classrooms/<int:pk>/consent", v.RoomConsentView.as_view()),
    path("classrooms/<int:pk>/assignments", v.AssignmentsView.as_view()),
    path("classrooms/<int:pk>/assignments/<int:assignment_id>/submissions", v.SubmissionView.as_view()),
    path("classrooms/<int:pk>/submissions/<int:submission_id>/review", v.SubmissionReviewView.as_view()),
    path("classrooms/<int:pk>/practices", v.PracticesView.as_view()),
    path("classrooms/<int:pk>/practices/<int:practice_id>/start", v.PracticeStartView.as_view()),
]
