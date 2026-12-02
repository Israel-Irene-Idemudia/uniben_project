from django.urls import path
from .v1_views import InboxView, ReadView, PreferencesView, PushTokenView

urlpatterns = []
for suffix in ("", "/"):
    urlpatterns += [path("notifications"+suffix, InboxView.as_view()), path("notifications/<int:pk>/read"+suffix, ReadView.as_view()), path("me/notification-preferences"+suffix, PreferencesView.as_view()), path("devices/push-token"+suffix, PushTokenView.as_view())]
