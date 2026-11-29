import csv
import json
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from agenda.models import Appointment, Payment, ScheduleBlock, TimeOff
from catalog.models import ServiceTemplate, Specialty
from clients.models import Client

from .models import Business, DailyClosure, Service


class OnboardingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="profesional@example.com",
            password="ClaveSegura123!",
        )
        self.unas = Specialty.objects.get(slug="unas")
        self.pestanas = Specialty.objects.get(slug="pestanas")
        self.cejas = Specialty.objects.get(slug="cejas")

    def test_requires_login(self):
        response = self.client.get(reverse("businesses:onboarding"))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)

    def test_onboarding_page_renders(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("businesses:onboarding"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Armemos tu espacio")
        self.assertContains(response, "Uñas")
        self.assertContains(response, "Semi permanente")

    def test_creates_business_and_selected_services(self):
        self.client.force_login(self.user)
        semi = ServiceTemplate.objects.get(
            specialty=self.unas,
            name="Semi permanente",
        )
        lifting = ServiceTemplate.objects.get(
            specialty=self.pestanas,
            name="Lifting",
        )

        response = self.client.post(
            reverse("businesses:onboarding"),
            {
                "business_name": "Nails Aral",
                "specialties": [self.unas.pk, self.pestanas.pk],
                "services": [semi.pk, lifting.pk],
            },
        )

        self.assertRedirects(response, reverse("businesses:dashboard"))
        business = Business.objects.get(owner=self.user)
        self.assertEqual(business.name, "Nails Aral")
        self.assertEqual(
            set(business.specialties.values_list("slug", flat=True)),
            {"unas", "pestanas"},
        )
        self.assertEqual(business.services.count(), 2)

        created_semi = business.services.get(name="Semi permanente")
        self.assertEqual(created_semi.specialty, self.unas)
        self.assertEqual(created_semi.duration_minutes, 60)
        self.assertIsNone(created_semi.price)

        created_lifting = business.services.get(name="Lifting")
        self.assertEqual(created_lifting.duration_minutes, 60)

    def test_requires_at_least_one_service(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("businesses:onboarding"),
            {
                "business_name": "Nails Aral",
                "specialties": [self.unas.pk],
                "services": [],
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Elegí al menos un servicio.")
        self.assertFalse(Business.objects.filter(owner=self.user).exists())

    def test_rejects_service_from_unselected_specialty(self):
        self.client.force_login(self.user)
        lifting = ServiceTemplate.objects.get(
            specialty=self.pestanas,
            name="Lifting",
        )

        response = self.client.post(
            reverse("businesses:onboarding"),
            {
                "business_name": "Nails Aral",
                "specialties": [self.unas.pk],
                "services": [lifting.pk],
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Hay servicios de rubros que no marcaste.")
        self.assertFalse(Business.objects.filter(owner=self.user).exists())

    def test_existing_business_redirects_to_dashboard(self):
        Business.objects.create(owner=self.user, name="Nails Aral")
        self.client.force_login(self.user)

        response = self.client.get(reverse("businesses:onboarding"))

        self.assertRedirects(response, reverse("businesses:dashboard"))

    def test_dashboard_without_business_redirects_to_onboarding(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("businesses:dashboard"))

        self.assertRedirects(response, reverse("businesses:onboarding"))


class DashboardTests(TestCase):
    def setUp(self):
        self.user_a = User.objects.create_user(
            email="a@example.com",
            password="ClaveSegura123!",
        )
        self.user_b = User.objects.create_user(
            email="b@example.com",
            password="ClaveSegura123!",
        )
        self.unas = Specialty.objects.get(slug="unas")
        self.pestanas = Specialty.objects.get(slug="pestanas")

        self.business_a = Business.objects.create(owner=self.user_a, name="Nails Aral")
        self.business_a.specialties.set([self.unas])
        self.service_a = Service.objects.create(
            business=self.business_a,
            specialty=self.unas,
            name="Semi A",
            duration_minutes=60,
            price=None,
        )

        self.business_b = Business.objects.create(owner=self.user_b, name="Lashes B")
        self.business_b.specialties.set([self.pestanas])
        self.service_b = Service.objects.create(
            business=self.business_b,
            specialty=self.pestanas,
            name="Lifting B",
            duration_minutes=60,
            price=15000,
        )

    def test_dashboard_shows_only_own_services(self):
        self.client.force_login(self.user_a)

        response = self.client.get(reverse("businesses:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Semi A")
        self.assertNotContains(response, "Lifting B")
        self.assertContains(response, "sin precio")

    def test_service_list_shows_active_and_archived_services(self):
        archived = Service.objects.create(
            business=self.business_a,
            specialty=self.unas,
            name="Servicio archivado",
            duration_minutes=45,
            is_active=False,
        )
        self.client.force_login(self.user_a)

        response = self.client.get(reverse("businesses:service_list"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Semi A")
        self.assertContains(response, "Servicio archivado")
        self.assertContains(response, "Reactivar")
        self.assertEqual(response.context["services_count"], 1)
        self.assertEqual(response.context["inactive_count"], 1)
        self.assertIn(archived, response.context["inactive_services"])

    def test_service_create_page_renders(self):
        self.client.force_login(self.user_a)

        response = self.client.get(reverse("businesses:service_create"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Nuevo servicio")
        self.assertContains(response, "Rubro")
        self.assertContains(response, "Uñas")

    def test_service_create_assigns_business_and_redirects(self):
        self.client.force_login(self.user_a)

        response = self.client.post(
            reverse("businesses:service_create"),
            {
                "specialty": self.unas.pk,
                "name": "Kapping",
                "duration_minutes": 45,
                "price": "",
                "is_active": "on",
            },
        )

        self.assertRedirects(response, reverse("businesses:service_list"))
        service = Service.objects.get(business=self.business_a, name="Kapping")
        self.assertEqual(service.specialty, self.unas)
        self.assertIsNone(service.price)

    def test_service_create_rejects_specialty_from_another_business(self):
        self.client.force_login(self.user_a)

        response = self.client.post(
            reverse("businesses:service_create"),
            {
                "specialty": self.pestanas.pk,
                "name": "Lifting",
                "duration_minutes": 60,
                "price": "",
                "is_active": "on",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Service.objects.filter(business=self.business_a, name="Lifting").exists())

    def test_service_edit_page_renders(self):
        self.client.force_login(self.user_a)

        response = self.client.get(reverse("businesses:service_edit", args=[self.service_a.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Editar servicio")
        self.assertContains(response, "Semi A")

    def test_service_edit_updates_own_service(self):
        self.client.force_login(self.user_a)

        response = self.client.post(
            reverse("businesses:service_edit", args=[self.service_a.pk]),
            {
                "specialty": self.unas.pk,
                "name": "Semi A actualizado",
                "duration_minutes": 75,
                "price": "12000",
                "is_active": "on",
            },
        )

        self.assertRedirects(response, reverse("businesses:service_list"))
        self.service_a.refresh_from_db()
        self.assertEqual(self.service_a.name, "Semi A actualizado")
        self.assertEqual(self.service_a.duration_minutes, 75)
        self.assertEqual(str(self.service_a.price), "12000.00")
        self.assertTrue(self.service_a.is_active)

    def test_deactivated_service_can_be_reactivated(self):
        self.service_a.is_active = False
        self.service_a.save(update_fields=("is_active", "updated_at"))
        self.client.force_login(self.user_a)

        response = self.client.get(reverse("businesses:service_list"))

        self.assertContains(response, "Todavía no tenés servicios activos")
        self.assertContains(response, "Semi A")
        self.assertContains(response, "Reactivar")

        response = self.client.post(
            reverse("businesses:service_activate", args=[self.service_a.pk])
        )

        self.assertRedirects(response, reverse("businesses:service_list"))
        self.service_a.refresh_from_db()
        self.assertTrue(self.service_a.is_active)

    def test_service_edit_rejects_duplicate_name(self):
        Service.objects.create(
            business=self.business_a,
            specialty=self.unas,
            name="Semi B",
            duration_minutes=60,
        )
        self.client.force_login(self.user_a)

        response = self.client.post(
            reverse("businesses:service_edit", args=[self.service_a.pk]),
            {
                "specialty": self.unas.pk,
                "name": "Semi B",
                "duration_minutes": 60,
                "price": "12000",
                "is_active": "on",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Ya tenés un servicio con ese nombre en este rubro.")
        self.service_a.refresh_from_db()
        self.assertEqual(self.service_a.name, "Semi A")

    def test_service_edit_rejects_negative_price(self):
        self.client.force_login(self.user_a)

        response = self.client.post(
            reverse("businesses:service_edit", args=[self.service_a.pk]),
            {
                "specialty": self.unas.pk,
                "name": "Semi A",
                "duration_minutes": 60,
                "price": "-100",
                "is_active": "on",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.service_a.refresh_from_db()
        self.assertIsNone(self.service_a.price)

    def test_service_edit_cannot_access_other_business_service(self):
        self.client.force_login(self.user_a)

        response = self.client.get(reverse("businesses:service_edit", args=[self.service_b.pk]))

        self.assertEqual(response.status_code, 404)

    def test_cannot_activate_other_business_service(self):
        self.client.force_login(self.user_a)

        response = self.client.post(
            reverse("businesses:service_activate", args=[self.service_b.pk])
        )

        self.assertEqual(response.status_code, 404)
        self.service_b.refresh_from_db()
        self.assertTrue(self.service_b.is_active)

    def test_cannot_archive_other_business_service(self):
        self.client.force_login(self.user_a)

        response = self.client.post(reverse("businesses:service_archive", args=[self.service_b.pk]))

        self.assertEqual(response.status_code, 404)
        self.service_b.refresh_from_db()
        self.assertTrue(self.service_b.is_active)

    def test_dashboard_shows_pending_collection_for_completed_appointments(self):
        client = Client.objects.create(
            business=self.business_a,
            name="Clienta con saldo",
            phone="11 5555 1111",
        )
        today = timezone.localdate()
        start_at = timezone.make_aware(
            datetime.combine(today, time(10, 0)),
            timezone.get_current_timezone(),
        )
        appointment = Appointment.objects.create(
            business=self.business_a,
            client=client,
            service=self.service_a,
            service_name=self.service_a.name,
            duration_minutes=self.service_a.duration_minutes,
            price=Decimal("12000.00"),
            start_at=start_at,
            end_at=start_at + timedelta(minutes=self.service_a.duration_minutes),
            status=Appointment.STATUS_COMPLETED,
        )
        Payment.record(appointment, Decimal("5000.00"), Appointment.PAYMENT_METHOD_CASH)
        self.client.force_login(self.user_a)

        response = self.client.get(reverse("businesses:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["month_pending"], Decimal("7000.00"))
        self.assertContains(response, "Tenés $7.000 por cobrar")
        self.assertContains(response, "Facturado del mes")

    def test_dashboard_summarizes_tomorrow_reminders(self):
        client = Client.objects.create(
            business=self.business_a,
            name="Clienta de mañana",
            phone="11 5555 1111",
        )
        tomorrow = timezone.localdate() + timedelta(days=1)
        start_at = timezone.make_aware(
            datetime.combine(tomorrow, time(10, 0)),
            timezone.get_current_timezone(),
        )
        Appointment.objects.create(
            business=self.business_a,
            client=client,
            service=self.service_a,
            service_name=self.service_a.name,
            duration_minutes=self.service_a.duration_minutes,
            price=self.service_a.price,
            start_at=start_at,
            end_at=start_at + timedelta(minutes=self.service_a.duration_minutes),
        )
        Appointment.objects.create(
            business=self.business_a,
            client=client,
            service=self.service_a,
            service_name=self.service_a.name,
            duration_minutes=self.service_a.duration_minutes,
            price=self.service_a.price,
            start_at=start_at + timedelta(hours=2),
            end_at=start_at + timedelta(hours=3),
            reminded_at=timezone.now(),
        )
        self.client.force_login(self.user_a)

        response = self.client.get(reverse("businesses:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["tomorrow_reminders_count"], 2)
        self.assertEqual(response.context["tomorrow_pending_reminders_count"], 1)
        self.assertContains(response, "Recordatorios de mañana")
        self.assertContains(response, "2 turnos agendados y 1 sin recordar")
        self.assertContains(response, reverse("agenda:reminders"))


class SettingsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="settings@example.com",
            password="ClaveSegura123!",
        )
        self.unas = Specialty.objects.get(slug="unas")
        self.business = Business.objects.create(
            owner=self.user,
            name="Nails Settings",
        )
        self.business.specialties.set([self.unas])
        self.client.force_login(self.user)

    def test_settings_updates_business_name_and_whatsapp(self):
        response = self.client.post(
            reverse("businesses:settings"),
            {
                "form_name": "business",
                "name": "  Nails Actualizado  ",
                "whatsapp": " 11 4444 5555 ",
                "specialties": [self.unas.pk],
            },
        )

        self.assertRedirects(response, reverse("businesses:settings"))
        self.business.refresh_from_db()
        self.assertEqual(self.business.name, "Nails Actualizado")
        self.assertEqual(self.business.whatsapp, "11 4444 5555")

    def test_settings_allows_empty_whatsapp(self):
        self.business.whatsapp = "11 4444 5555"
        self.business.save(update_fields=("whatsapp", "updated_at"))

        response = self.client.post(
            reverse("businesses:settings"),
            {
                "form_name": "business",
                "name": "Nails Settings",
                "whatsapp": "",
                "specialties": [self.unas.pk],
            },
        )

        self.assertRedirects(response, reverse("businesses:settings"))
        self.business.refresh_from_db()
        self.assertEqual(self.business.whatsapp, "")
        self.assertContains(
            self.client.get(reverse("businesses:settings")),
            "Tu WhatsApp se agrega al final de los recordatorios",
        )


class ExportAndBackupTests(TestCase):
    def setUp(self):
        self.user_a = User.objects.create_user(
            email="export-a@example.com",
            password="ClaveSegura123!",
        )
        self.user_b = User.objects.create_user(
            email="export-b@example.com",
            password="ClaveSegura123!",
        )
        self.unas = Specialty.objects.get(slug="unas")
        self.business_a = Business.objects.create(owner=self.user_a, name="Export A")
        self.business_a.specialties.set([self.unas])
        self.service_a = Service.objects.create(
            business=self.business_a,
            specialty=self.unas,
            name="Semi",
            duration_minutes=60,
            price=Decimal("12000.00"),
        )
        self.client_a = Client.objects.create(
            business=self.business_a,
            name="Clienta A",
            phone="1111111111",
        )
        self.day = timezone.localdate().replace(day=15)
        self.start_at = timezone.make_aware(datetime.combine(self.day, time(10, 0)))

        self.appointment = Appointment.objects.create(
            business=self.business_a,
            client=self.client_a,
            service=self.service_a,
            service_name=self.service_a.name,
            duration_minutes=60,
            price=Decimal("12000.00"),
            start_at=self.start_at,
            end_at=self.start_at + timedelta(minutes=60),
            status=Appointment.STATUS_COMPLETED,
            notes="Nota de prueba",
        )
        Payment.record(
            self.appointment,
            Decimal("5000.00"),
            Appointment.PAYMENT_METHOD_CASH,
            "seña",
        )
        Payment.record(
            self.appointment,
            Decimal("7000.00"),
            Appointment.PAYMENT_METHOD_TRANSFER,
            "saldo",
        )

        self.business_b = Business.objects.create(owner=self.user_b, name="Export B")
        service_b = Service.objects.create(
            business=self.business_b,
            specialty=self.unas,
            name="Servicio B",
            duration_minutes=60,
            price=Decimal("9000.00"),
        )
        other_client = Client.objects.create(business=self.business_b, name="Clienta B")
        self.appointment_b = Appointment.objects.create(
            business=self.business_b,
            client=other_client,
            service=service_b,
            service_name="Servicio B",
            duration_minutes=60,
            price=Decimal("9000.00"),
            start_at=self.start_at,
            end_at=self.start_at + timedelta(minutes=60),
            status=Appointment.STATUS_COMPLETED,
        )
        Payment.record(
            self.appointment_b,
            Decimal("9000.00"),
            Appointment.PAYMENT_METHOD_CASH,
        )
        self.client.force_login(self.user_a)

    def _csv_rows(self, response):
        text = response.content.decode("utf-8-sig")
        lines = [line for line in text.splitlines() if not line.startswith("sep=")]
        return list(csv.reader(lines, delimiter=";"))

    def test_export_appointments_shows_totals_and_only_own_business(self):
        response = self.client.get(reverse("businesses:export_appointments"))

        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response["Content-Disposition"])
        rows = self._csv_rows(response)
        self.assertEqual(rows[0][8:10], ["Total cobrado", "Medios de pago"])
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][2], "Clienta A")
        self.assertEqual(rows[1][6], "Completado")
        self.assertEqual(rows[1][8], "12000.00")
        self.assertIn("Efectivo", rows[1][9])
        self.assertIn("Transferencia", rows[1][9])
        self.assertEqual(rows[1][10], "Nota de prueba")
        self.assertNotIn("Clienta B", response.content.decode())

    def test_export_income_filters_by_month_and_reports_collected_total(self):
        month = f"{self.day:%Y-%m}"

        response = self.client.get(reverse("businesses:export_income"), {"mes": month})

        rows = self._csv_rows(response)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0][4:6], ["Total cobrado", "Medios de pago"])
        self.assertEqual(rows[1][4], "12000.00")
        self.assertIn(month, response["Content-Disposition"])

        other_month = self.client.get(
            reverse("businesses:export_income"),
            {"mes": f"{(self.day.replace(year=self.day.year - 1)):%Y-%m}"},
        )
        self.assertEqual(len(self._csv_rows(other_month)), 1)

    def test_export_income_ignores_invalid_month(self):
        response = self.client.get(reverse("businesses:export_income"), {"mes": "2026-13"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(self._csv_rows(response)), 2)

    def test_backup_includes_payments_and_scopes_data(self):
        ScheduleBlock.objects.create(
            business=self.business_a,
            weekday=0,
            start_time=time(9, 0),
            end_time=time(18, 0),
        )
        TimeOff.objects.create(
            business=self.business_a,
            start_date=self.day,
            end_date=self.day,
            reason="Feriado",
        )

        response = self.client.get(reverse("businesses:backup"))

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content)
        self.assertEqual(payload["app"], "Elaris")
        self.assertEqual(payload["version"], 2)
        self.assertEqual(payload["account"]["email"], self.user_a.email)
        self.assertEqual(payload["business"]["name"], "Export A")
        self.assertEqual(len(payload["services"]), 1)
        self.assertEqual(len(payload["clients"]), 1)
        self.assertEqual(len(payload["schedule_blocks"]), 1)
        self.assertEqual(len(payload["time_off"]), 1)
        self.assertEqual(len(payload["appointments"]), 1)
        payments = payload["appointments"][0]["payments"]
        self.assertEqual(len(payments), 2)
        # Payment se ordering deja el cobro más reciente primero.
        self.assertEqual(payments[0]["amount"], "7000.00")
        self.assertEqual(payments[0]["method"], "transfer")
        self.assertEqual(payments[0]["note"], "saldo")
        self.assertEqual(payments[0]["kind"], "balance")
        self.assertEqual(payments[1]["amount"], "5000.00")
        self.assertEqual(payments[1]["kind"], "deposit")
        self.assertNotIn("Clienta B", response.content.decode())

    def test_backup_records_payment_void_audit(self):
        payment = Payment.objects.get(amount=Decimal("5000.00"))
        self.client.post(
            reverse(
                "agenda:payment_void",
                args=[self.appointment.pk, payment.pk],
            ),
            {"reason": "seña duplicada"},
        )

        response = self.client.get(reverse("businesses:backup"))
        payload = json.loads(response.content)
        voided = next(
            item for item in payload["appointments"][0]["payments"] if item["amount"] == "5000.00"
        )

        self.assertTrue(voided["is_void"])
        self.assertIsNotNone(voided["voided_at"])
        self.assertEqual(voided["voided_by"], self.user_a.email)
        self.assertEqual(voided["void_reason"], "seña duplicada")


class DailyClosureAndHelpTests(TestCase):
    def setUp(self):
        self.user_a = User.objects.create_user(
            email="cierre-a@example.com",
            password="ClaveSegura123!",
        )
        self.user_b = User.objects.create_user(
            email="cierre-b@example.com",
            password="ClaveSegura123!",
        )
        self.unas = Specialty.objects.get(slug="unas")
        self.business_a = Business.objects.create(owner=self.user_a, name="Cierre A")
        self.business_a.specialties.set([self.unas])
        self.business_b = Business.objects.create(owner=self.user_b, name="Cierre B")
        self.business_b.specialties.set([self.unas])
        self.service_a = Service.objects.create(
            business=self.business_a,
            specialty=self.unas,
            name="Semi",
            duration_minutes=60,
            price=Decimal("12000.00"),
        )
        self.service_b = Service.objects.create(
            business=self.business_b,
            specialty=self.unas,
            name="Semi B",
            duration_minutes=60,
            price=Decimal("12000.00"),
        )
        self.client_a = Client.objects.create(
            business=self.business_a,
            name="Clienta A",
            phone="11 5555 1111",
        )
        self.client_b = Client.objects.create(
            business=self.business_b,
            name="Clienta B",
            phone="11 5555 2222",
        )
        self.today = timezone.localdate()
        self.client.force_login(self.user_a)

    def _appointment(
        self,
        day,
        hour=9,
        status=Appointment.STATUS_COMPLETED,
        price=Decimal("12000.00"),
        business=None,
        client=None,
        service=None,
    ):
        business = business or self.business_a
        client = client or self.client_a
        service = service or self.service_a
        start_at = timezone.make_aware(
            datetime.combine(day, time(hour, 0)),
            timezone.get_current_timezone(),
        )
        return Appointment.objects.create(
            business=business,
            client=client,
            service=service,
            service_name=service.name,
            duration_minutes=service.duration_minutes,
            price=price,
            start_at=start_at,
            end_at=start_at + timedelta(minutes=service.duration_minutes),
            status=status,
        )

    def test_closure_page_computes_snapshot_for_own_business(self):
        appointment = self._appointment(self.today)
        Payment.record(appointment, Decimal("5000.00"), Appointment.PAYMENT_METHOD_CASH)
        other = self._appointment(
            self.today,
            hour=11,
            business=self.business_b,
            client=self.client_b,
            service=self.service_b,
        )
        Payment.record(other, Decimal("9000.00"), Appointment.PAYMENT_METHOD_CASH)

        response = self.client.get(
            reverse("businesses:daily_closure"),
            {"fecha": self.today.isoformat()},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["stats"]["billed_total"], Decimal("12000.00"))
        self.assertEqual(response.context["stats"]["collected_total"], Decimal("5000.00"))
        self.assertEqual(response.context["stats"]["pending_total"], Decimal("7000.00"))
        self.assertContains(response, "$12.000")
        self.assertContains(response, "$7.000")
        self.assertNotIn("Clienta B", response.content.decode())

    def test_closure_saves_computed_totals_not_post_values(self):
        appointment = self._appointment(self.today)
        Payment.record(appointment, Decimal("5000.00"), Appointment.PAYMENT_METHOD_CASH)

        response = self.client.post(
            reverse("businesses:daily_closure"),
            {
                "day": self.today.isoformat(),
                "cash_difference": "500",
                "notes": "Sobró efectivo",
                "billed_total": "999999",
                "collected_total": "999999",
            },
        )

        self.assertEqual(response.status_code, 302)
        closure = DailyClosure.objects.get(business=self.business_a, day=self.today)
        self.assertEqual(closure.billed_total, Decimal("12000.00"))
        self.assertEqual(closure.collected_total, Decimal("5000.00"))
        self.assertEqual(closure.pending_total, Decimal("7000.00"))
        self.assertEqual(closure.cash_difference, Decimal("500.00"))
        self.assertEqual(closure.notes, "Sobró efectivo")
        self.assertEqual(closure.cash_difference_label, "Sobró $500,00")

    def test_closure_updates_existing_day_without_duplicating(self):
        data = {
            "day": self.today.isoformat(),
            "cash_difference": "-300",
            "notes": "Faltó efectivo",
        }
        self.client.post(reverse("businesses:daily_closure"), data)
        self.client.post(
            reverse("businesses:daily_closure"),
            {**data, "notes": "Faltó efectivo, se ajustó"},
        )

        closures = DailyClosure.objects.filter(business=self.business_a, day=self.today)
        self.assertEqual(closures.count(), 1)
        self.assertEqual(closures.get().notes, "Faltó efectivo, se ajustó")
        self.assertEqual(closures.get().cash_difference_label, "Faltó $300,00")

    def test_help_page_explains_daily_flow(self):
        response = self.client.get(reverse("businesses:help"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Cómo usar Elaris")
        self.assertContains(response, "Qué hacer hoy")
        self.assertContains(response, "Cerrar caja")

    def test_dashboard_action_center_counts_pending_work(self):
        self._appointment(self.today, hour=9, status=Appointment.STATUS_SCHEDULED)
        partial = self._appointment(self.today, hour=11)
        Payment.record(partial, Decimal("5000.00"), Appointment.PAYMENT_METHOD_CASH)
        inactive_client = Client.objects.create(
            business=self.business_a,
            name="Clienta inactiva",
            phone="11 5555 3333",
        )
        old_day = self.today - timedelta(days=40)
        self._appointment(old_day, hour=10, client=inactive_client)

        response = self.client.get(reverse("businesses:dashboard"))

        self.assertEqual(response.status_code, 200)
        actions = {item["label"]: item["count"] for item in response.context["action_items"]}
        self.assertEqual(actions["Confirmar turnos"], 1)
        self.assertEqual(actions["Enviar recordatorios"], 1)
        self.assertEqual(actions["Cobrar saldos"], 1)
        self.assertEqual(actions["Recontactar clientas"], 1)
        self.assertContains(response, "Tu cola de trabajo")
        self.assertContains(response, "Cerrar caja")

    def test_service_create_prefills_specialty_from_querystring(self):
        response = self.client.get(
            reverse("businesses:service_create"),
            {"rubro": self.unas.pk},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["form"].initial["specialty"], self.unas)
