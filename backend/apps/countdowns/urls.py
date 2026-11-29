from django.urls import path

from apps.countdowns import views

urlpatterns = [
    path("countdowns/", views.countdowns, name="countdowns"),
    path("countdowns/<int:pk>/", views.countdown_detail, name="countdown-detail"),
    path("countdowns/<int:pk>/broken/", views.countdown_broken, name="countdown-broken"),
]
