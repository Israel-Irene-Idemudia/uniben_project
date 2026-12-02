from django.db import models
from django.conf import settings

SERVER_ACTIONS = ("onboarding.account_created", "quest.accept", "quest.complete", "quest.claim", "past_questions.start", "past_questions.answer", "past_questions.feedback", "past_questions.submit", "past_questions.competitive_submit", "past_questions.expire", "leaderboard.view", "feed.interaction", "notification.created", "notification.delivered", "notification.opened")

class UserActivity(models.Model):
    """Track user actions for analytics"""
    ACTION_CHOICES = [
        ('login', 'Login'),
        ('cbt_start', 'CBT Quiz Started'),
        ('cbt_submit', 'CBT Quiz Submitted'),
        ('pdf_view', 'PDF Viewed'),
        ('news_view', 'News Viewed'),
        ('event_view', 'Event Viewed'),
        ('timetable_view', 'Timetable Viewed'),
        ('map_view', 'Map Viewed'),
        ('ai_chat', 'AI Chat Used'),
        ('course_view', 'Course Viewed'),
        ('search_not_found', 'Search Not Found'),
    ] + [(name, name) for name in SERVER_ACTIONS]
    
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    action = models.CharField(max_length=50, choices=ACTION_CHOICES)
    timestamp = models.DateTimeField(auto_now_add=True)
    metadata = models.JSONField(default=dict, blank=True)
    source = models.CharField(max_length=20, default="legacy")
    source_key = models.CharField(max_length=200, unique=True, null=True, blank=True)
    
    class Meta:
        indexes = [
            models.Index(fields=['action', 'timestamp']),
            models.Index(fields=['user', 'timestamp']),
        ]
        ordering = ['-timestamp']
    
    def __str__(self):
        return f"{self.user.username} - {self.action} at {self.timestamp}"
