from django.urls import path
from .views import AcceptQuestView, CompleteQuestView, ForMeView

urlpatterns = []
for suffix in ["", "/"]:
    urlpatterns += [
        path("quests/for-me" + suffix, ForMeView.as_view(), name="v1-quests-for-me" if not suffix else None),
        path("quests/<int:quest_id>/accept" + suffix, AcceptQuestView.as_view(), name="v1-quest-accept" if not suffix else None),
        path("quests/<int:quest_id>/complete" + suffix, CompleteQuestView.as_view(), name="v1-quest-complete" if not suffix else None),
    ]
