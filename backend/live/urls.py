from django.urls import path

from .views import LiveTicketView

urlpatterns = [path("live/ticket/", LiveTicketView.as_view(), name="live-ticket")]
