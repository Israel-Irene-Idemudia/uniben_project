from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from accounts.permissions import IsNotSuspended
from common.views import V1ListAPIView, V1APIView
from .models import News
from .services import eligible_news
from common.idempotency import idempotent
from cbt.past_questions_serializers import StrictSerializer
from .feed import expose_feed, interact


class PublishedNewsSerializer(serializers.ModelSerializer):
    class Meta:
        model = News
        fields = ["id", "title", "content", "image", "source", "publish_at", "expires_at", "deep_link"]


class NewsListView(V1ListAPIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]
    serializer_class = PublishedNewsSerializer

    def get_queryset(self):
        return eligible_news(self.request.user)


class NewsDetailView(V1APIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]

    def get(self, request, pk):
        return Response(PublishedNewsSerializer(get_object_or_404(eligible_news(request.user), pk=pk)).data)


class FeedView(V1APIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]

    def get(self, request):
        return Response(expose_feed(request.user))


class InteractionInput(StrictSerializer):
    action = serializers.ChoiceField(choices=["seen", "opened", "paused", "skipped", "clicked"])


class FeedInteractionView(V1APIView):
    permission_classes = [IsAuthenticated, IsNotSuspended]

    @idempotent
    def post(self, request, key):
        data = InteractionInput(data=request.data)
        data.is_valid(raise_exception=True)
        row = interact(request.user, key, data.validated_data["action"])
        return Response({"id": row.pk, "action": row.action}, status=201)
