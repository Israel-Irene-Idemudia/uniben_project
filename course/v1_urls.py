from django.urls import path
from . import learning_views as v

urlpatterns = [
    path("ai/rag", v.RagView.as_view()),
    path("learning/courses", v.CoursesView.as_view()),
    path("learning/courses/<int:pk>", v.CourseView.as_view()),
    path("learning/courses/<int:pk>/publish", v.PublishView.as_view()),
    path("learning/courses/<int:pk>/costs", v.CourseCostsView.as_view()),
    path("learning/sections/<int:pk>/progress", v.ProgressView.as_view()),
    path("learning/sections/<int:pk>/audio/<str:mode>", v.AudioView.as_view()),
    path("learning/sources/<int:pk>/rights", v.RightsView.as_view()),
    path("learning/explanations", v.ExplanationQueueView.as_view()),
    path("learning/explanations/<int:pk>/review", v.ExplanationReviewView.as_view()),
    path("learning/sections/<int:pk>/pipeline", v.PipelineView.as_view()),
]
