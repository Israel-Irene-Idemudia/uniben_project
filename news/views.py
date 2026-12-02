from django.shortcuts import render
from rest_framework import generics, permissions
from .models import News
from .serializers import NewsSerializer
from .services import eligible_news
from common.services import log_audit


class IsAdminOrReadOnly(permissions.BasePermission):
    """
    Custom permission to only allow admin users to edit/delete.
    """
    def has_permission(self, request, view):
        # Read permissions are allowed for any request
        if request.method in permissions.SAFE_METHODS:
            return True
        # Write permissions only for staff users
        return request.user and request.user.is_staff


class NewsListAPI(generics.ListCreateAPIView):
    queryset = News.objects.all().order_by('-created_at')
    serializer_class = NewsSerializer
    permission_classes = [IsAdminOrReadOnly]

    def get_queryset(self):
        return eligible_news(self.request.user)

    def perform_create(self, serializer):
        item = serializer.save(author=self.request.user, verification_state="unverified")
        log_audit(actor=self.request.user, action="news.create", target_type="News", target_id=item.pk, reason="Legacy author created unverified news")


class NewsDetailAPI(generics.RetrieveUpdateDestroyAPIView):
    queryset = News.objects.all()
    serializer_class = NewsSerializer
    permission_classes = [IsAdminOrReadOnly]

    def get_queryset(self):
        return News.objects.all() if self.request.user.is_staff and self.request.method not in permissions.SAFE_METHODS else eligible_news(self.request.user)

    def perform_update(self, serializer):
        item = serializer.save(verification_state="unverified")
        log_audit(actor=self.request.user, action="news.edit", target_type="News", target_id=item.pk, reason="Legacy edit invalidated verification")

    def perform_destroy(self, instance):
        instance.verification_state = "rejected"
        instance.save(update_fields=["verification_state", "updated_at"])
        log_audit(actor=self.request.user, action="news.retire", target_type="News", target_id=instance.pk, reason="Legacy delete request retired content without erasing history")
