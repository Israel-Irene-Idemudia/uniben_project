from django.urls import path
from .v1_views import RegisterEventView

urlpatterns = [
    path("events/<int:event_id>/register", RegisterEventView.as_view(), name="v1-event-register"),
    path("events/<int:event_id>/register/", RegisterEventView.as_view()),
]
