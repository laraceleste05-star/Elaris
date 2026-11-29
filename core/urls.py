from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.landing, name="landing"),
    path("health/", views.health, name="health"),
    path("internal/cron/recordatorios", views.cron_reminders, name="cron_reminders"),
    path("sw.js", views.service_worker, name="service_worker"),
]
