from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import AskView, AssistantView, ConversationViewSet, ProposalViewSet, TurnViewSet

router = DefaultRouter()
router.include_root_view = False
router.register("assistant/conversations", ConversationViewSet, basename="conversation")
router.register("assistant/turns", TurnViewSet, basename="turn")
router.register("assistant/proposals", ProposalViewSet, basename="proposal")

urlpatterns = [
    path("assistant/", AssistantView.as_view(), name="assistant"),
    path("assistant/questions/", AskView.as_view(), name="assistant-ask"),
    path("", include(router.urls)),
]
