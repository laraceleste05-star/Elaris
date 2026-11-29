import tomllib
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import User
from agenda.reminders import ReminderResult


class PublicPagesTests(TestCase):
    def test_landing_renders_for_anonymous_user(self):
        response = self.client.get(reverse("core:landing"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Elaris")
        self.assertContains(response, "Crear mi cuenta")
        self.assertContains(response, "Cómo funciona")
        self.assertContains(response, "Tu menú de servicios")

    def test_landing_redirects_authenticated_user(self):
        user = User.objects.create_user(
            email="landing@example.com",
            password="ClaveSegura123!",
        )
        self.client.force_login(user)

        response = self.client.get(reverse("core:landing"))

        self.assertRedirects(
            response,
            reverse("businesses:dashboard"),
            fetch_redirect_response=False,
        )

    def test_health_check(self):
        response = self.client.get(reverse("core:health"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})


class CronRemindersTests(TestCase):
    url = reverse("core:cron_reminders")

    @override_settings(CRON_SECRET="")
    def test_missing_secret_fails_closed(self):
        with patch("core.views.send_reminders") as send:
            response = self.client.get(self.url, HTTP_AUTHORIZATION="Bearer cualquier-cosa")

        self.assertEqual(response.status_code, 503)
        self.assertIn("CRON_SECRET", response.json()["error"])
        send.assert_not_called()

    @override_settings(CRON_SECRET="secreto-de-cron-de-test")
    def test_wrong_secret_is_rejected(self):
        with patch("core.views.send_reminders") as send:
            response = self.client.get(self.url, HTTP_AUTHORIZATION="Bearer incorrecto")

        self.assertEqual(response.status_code, 401)
        send.assert_not_called()

    @override_settings(CRON_SECRET="secreto-de-cron-de-test")
    def test_valid_cron_call_sends_tomorrow_reminders(self):
        result = ReminderResult(sent=2, skipped=1, failed=0)
        with patch("core.views.send_reminders", return_value=result) as send:
            response = self.client.get(
                self.url,
                HTTP_AUTHORIZATION="Bearer secreto-de-cron-de-test",
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"ok": True, "sent": 2, "skipped": 1, "failed": 0},
        )
        send.assert_called_once_with(days=1)

    @override_settings(CRON_SECRET="secreto-de-cron-de-test")
    def test_cron_endpoint_only_allows_get(self):
        response = self.client.post(
            self.url,
            HTTP_AUTHORIZATION="Bearer secreto-de-cron-de-test",
        )

        self.assertEqual(response.status_code, 405)

    @override_settings(CRON_SECRET="secreto-de-cron-de-test")
    def test_cron_failure_returns_500_without_details(self):
        with patch("core.views.send_reminders", side_effect=RuntimeError("boom")):
            response = self.client.get(
                self.url,
                HTTP_AUTHORIZATION="Bearer secreto-de-cron-de-test",
            )

        self.assertEqual(response.status_code, 500)
        self.assertNotIn("boom", response.content.decode())


class DependencyFilesTests(TestCase):
    def test_requirements_and_pyproject_declare_the_same_packages(self):
        root = Path(settings.BASE_DIR)
        with (root / "pyproject.toml").open("rb") as project_file:
            declared = set(tomllib.load(project_file)["project"]["dependencies"])

        required = {
            line.strip()
            for line in (root / "requirements.txt").read_text().splitlines()
            if line.strip() and not line.lstrip().startswith(("#", "-"))
        }

        self.assertEqual(declared, required)
