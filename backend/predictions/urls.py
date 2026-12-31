from django.urls import path

from .views import LateWarningsView

urlpatterns = [path("predictions/late/", LateWarningsView.as_view(), name="late-warnings")]
