from datetime import datetime, time, timedelta
from decimal import Decimal
from io import StringIO
from smtplib import SMTPException
from unittest.mock import patch

from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from businesses.models import Business, Service
from catalog.models import Specialty
from clients.models import Client

from .models import Appointment, Payment, ScheduleBlock, TimeOff


class AgendaTestBase(TestCase):
    def setUp(self):
        self.unas = Specialty.objects.get(slug="unas")
        self.user_a = User.objects.create_user(
            email="agenda-a@example.com",
            password="ClaveSegura123!",
        )
        self.user_b = User.objects.create_user(
            email="agenda-b@example.com",
            password="ClaveSegura123!",
        )
        self.business_a = Business.objects.create(owner=self.user_a, name="Agenda A")
        self.business_a.specialties.set([self.unas])
        self.business_b = Business.objects.create(owner=self.user_b, name="Agenda B")
        self.business_b.specialties.set([self.unas])

        self.service_a = Service.objects.create(
            business=self.business_a,
            specialty=self.unas,
            name="Semi permanente",
            duration_minutes=60,
            price=Decimal("12000.00"),
        )
        self.service_b = Service.objects.create(
            business=self.business_b,
            specialty=self.unas,
            name="Servicio de B",
            duration_minutes=60,
            price=Decimal("9000.00"),
        )
        self.client_a = Client.objects.create(
            business=self.business_a,
            name="Cliente A",
            phone="11 5555 1111",
        )
        self.client_b = Client.objects.create(
            business=self.business_b,
            name="Cliente B",
            phone="11 5555 2222",
        )
        self.today = timezone.localdate()
        self.future_day = self.today + timedelta(days=7)

    def _create_week_schedule(self, business=None):
        business = business or self.business_a
        for weekday in range(7):
            ScheduleBlock.objects.create(
                business=business,
                weekday=weekday,
                start_time=time(9, 0),
                end_time=time(19, 0),
            )

    def _start_at(self, day=None, hour=10, minute=0):
        day = day or self.future_day
        return timezone.make_aware(
            datetime.combine(day, time(hour, minute)),
            timezone.get_current_timezone(),
        )

    def _appointment(
        self,
        *,
        day=None,
        hour=10,
        status=Appointment.STATUS_SCHEDULED,
        price=Decimal("12000.00"),
        business=None,
        client=None,
        service=None,
        reminded_at=None,
    ):
        business = business or self.business_a
        client = client or self.client_a
        service = service or self.service_a
        start_at = self._start_at(day, hour)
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
            reminded_at=reminded_at,
        )

    def _payment(
        self,
        appointment,
        amount,
        method=Appointment.PAYMENT_METHOD_CASH,
        note="",
    ):
        return Payment.record(appointment, Decimal(amount), method, note)

    def _formset_data(self, rows, initial_forms=0):
        data = {
            "blocks-TOTAL_FORMS": str(len(rows)),
            "blocks-INITIAL_FORMS": str(initial_forms),
            "blocks-MIN_NUM_FORMS": "0",
            "blocks-MAX_NUM_FORMS": "1000",
        }
        for index, row in enumerate(rows):
            for key, value in row.items():
                data[f"blocks-{index}-{key}"] = value
        return data


class AgendaAccessTests(AgendaTestBase):
    def test_agenda_requires_login(self):
        for url in (
            reverse("agenda:week"),
            reverse("agenda:day"),
            reverse("agenda:reminders"),
            reverse("agenda:schedule"),
            reverse("agenda:income"),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 302)
                self.assertIn(reverse("accounts:login"), response.url)

    def test_agenda_requires_business(self):
        user_without_business = User.objects.create_user(
            email="sin-agenda@example.com",
            password="ClaveSegura123!",
        )
        self.client.force_login(user_without_business)

        for url in (
            reverse("agenda:week"),
            reverse("agenda:day"),
            reverse("agenda:reminders"),
            reverse("agenda:schedule"),
            reverse("agenda:income"),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertRedirects(response, reverse("businesses:onboarding"))


class ScheduleTests(AgendaTestBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.user_a)

    def test_schedule_page_renders(self):
        response = self.client.get(reverse("agenda:schedule"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Tus horarios")
        self.assertContains(response, "Usar horario sugerido")
        self.assertContains(response, "Días libres")

    def test_schedule_post_creates_block_for_own_business(self):
        data = self._formset_data([{"weekday": "0", "start_time": "09:00", "end_time": "13:00"}])

        response = self.client.post(reverse("agenda:schedule"), data)

        self.assertRedirects(response, reverse("agenda:schedule"))
        block = ScheduleBlock.objects.get(business=self.business_a)
        self.assertEqual(block.weekday, 0)
        self.assertEqual(block.start_time, time(9, 0))
        self.assertEqual(block.end_time, time(13, 0))
        self.assertFalse(ScheduleBlock.objects.filter(business=self.business_b).exists())

    def test_schedule_ignores_blank_extra_form(self):
        data = self._formset_data(
            [
                {"weekday": "0", "start_time": "09:00", "end_time": "13:00"},
                {"weekday": "", "start_time": "", "end_time": ""},
            ]
        )

        response = self.client.post(reverse("agenda:schedule"), data)

        self.assertRedirects(response, reverse("agenda:schedule"))
        self.assertEqual(ScheduleBlock.objects.filter(business=self.business_a).count(), 1)

    def test_schedule_rejects_overlapping_blocks(self):
        data = self._formset_data(
            [
                {"weekday": "0", "start_time": "09:00", "end_time": "12:00"},
                {"weekday": "0", "start_time": "11:00", "end_time": "13:00"},
            ]
        )

        response = self.client.post(reverse("agenda:schedule"), data)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "se superpone")
        self.assertEqual(ScheduleBlock.objects.filter(business=self.business_a).count(), 0)

    def test_schedule_can_delete_existing_block(self):
        block = ScheduleBlock.objects.create(
            business=self.business_a,
            weekday=0,
            start_time=time(9, 0),
            end_time=time(13, 0),
        )
        data = self._formset_data(
            [
                {
                    "id": str(block.pk),
                    "weekday": "0",
                    "start_time": "09:00",
                    "end_time": "13:00",
                    "DELETE": "on",
                }
            ],
            initial_forms=1,
        )

        response = self.client.post(reverse("agenda:schedule"), data)

        self.assertRedirects(response, reverse("agenda:schedule"))
        self.assertFalse(ScheduleBlock.objects.filter(pk=block.pk).exists())

    def test_suggested_schedule_creates_blocks(self):
        response = self.client.post(reverse("agenda:schedule_suggested"))

        self.assertRedirects(response, reverse("agenda:schedule"))
        blocks = ScheduleBlock.objects.filter(business=self.business_a)
        self.assertEqual(blocks.count(), 11)
        self.assertEqual(blocks.filter(weekday=5).count(), 1)
        self.assertEqual(blocks.filter(weekday=6).count(), 0)

    def test_suggested_schedule_does_not_duplicate_existing_blocks(self):
        ScheduleBlock.objects.create(
            business=self.business_a,
            weekday=0,
            start_time=time(9, 0),
            end_time=time(13, 0),
        )

        response = self.client.post(reverse("agenda:schedule_suggested"))

        self.assertRedirects(response, reverse("agenda:schedule"))
        self.assertEqual(ScheduleBlock.objects.filter(business=self.business_a).count(), 1)

    def test_schedule_only_renders_own_blocks(self):
        own_block = ScheduleBlock.objects.create(
            business=self.business_a,
            weekday=0,
            start_time=time(6, 15),
            end_time=time(8, 0),
        )
        ScheduleBlock.objects.create(
            business=self.business_b,
            weekday=1,
            start_time=time(10, 0),
            end_time=time(12, 0),
        )

        response = self.client.get(reverse("agenda:schedule"))

        self.assertEqual(response.status_code, 200)
        self.assertIn(own_block, response.context["formset"].get_queryset())
        self.assertNotIn(
            ScheduleBlock.objects.get(business=self.business_b),
            response.context["formset"].get_queryset(),
        )

    def test_time_off_create_and_delete(self):
        response = self.client.post(
            reverse("agenda:time_off_create"),
            {
                "start_date": self.future_day.isoformat(),
                "end_date": self.future_day.isoformat(),
                "reason": "Trámite",
            },
        )

        self.assertRedirects(response, reverse("agenda:schedule"))
        time_off = TimeOff.objects.get(business=self.business_a)
        self.assertEqual(time_off.start_date, self.future_day)
        self.assertTrue(time_off.is_single_day)

        response = self.client.post(reverse("agenda:time_off_delete", args=[time_off.pk]))

        self.assertRedirects(response, reverse("agenda:schedule"))
        self.assertFalse(TimeOff.objects.filter(pk=time_off.pk).exists())

    def test_time_off_rejects_end_before_start(self):
        response = self.client.post(
            reverse("agenda:time_off_create"),
            {
                "start_date": self.future_day.isoformat(),
                "end_date": (self.future_day - timedelta(days=1)).isoformat(),
                "reason": "",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "La fecha de fin no puede ser anterior a la de inicio.",
        )
        self.assertFalse(TimeOff.objects.filter(business=self.business_a).exists())

    def test_time_off_cannot_be_deleted_from_another_business(self):
        time_off_b = TimeOff.objects.create(
            business=self.business_b,
            start_date=self.future_day,
            end_date=self.future_day,
        )

        response = self.client.post(reverse("agenda:time_off_delete", args=[time_off_b.pk]))

        self.assertEqual(response.status_code, 404)
        self.assertTrue(TimeOff.objects.filter(pk=time_off_b.pk).exists())

    def test_post_only_schedule_actions_reject_get(self):
        for url in (
            reverse("agenda:schedule_suggested"),
            reverse("agenda:time_off_create"),
            reverse("agenda:time_off_delete", args=[1]),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 405)


class AvailabilityTests(AgendaTestBase):
    def setUp(self):
        super().setUp()
        self._create_week_schedule()
        self.client.force_login(self.user_a)

    def test_availability_lists_slots(self):
        response = self.client.get(
            reverse("agenda:availability"),
            {"fecha": self.future_day.isoformat(), "servicio": self.service_a.pk},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "09:00")
        self.assertContains(response, "18:00")
        self.assertContains(response, "Turnos de 60 min")

    def test_availability_excludes_existing_appointment(self):
        self._appointment(day=self.future_day, hour=10)

        response = self.client.get(
            reverse("agenda:availability"),
            {"fecha": self.future_day.isoformat(), "servicio": self.service_a.pk},
        )

        self.assertNotContains(response, "10:00")
        self.assertContains(response, "11:00")

    def test_availability_respects_time_off(self):
        TimeOff.objects.create(
            business=self.business_a,
            start_date=self.future_day,
            end_date=self.future_day,
        )

        response = self.client.get(
            reverse("agenda:availability"),
            {"fecha": self.future_day.isoformat(), "servicio": self.service_a.pk},
        )

        self.assertContains(response, "Este día está marcado como libre")
        self.assertNotContains(response, "09:00")

    def test_availability_ignores_service_from_another_business(self):
        response = self.client.get(
            reverse("agenda:availability"),
            {"fecha": self.future_day.isoformat(), "servicio": self.service_b.pk},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Elegí un servicio para ver los horarios disponibles.")
        self.assertNotContains(response, "09:00")

    def test_availability_handles_invalid_service_id(self):
        response = self.client.get(
            reverse("agenda:availability"),
            {"fecha": self.future_day.isoformat(), "servicio": "no-es-un-id"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Elegí un servicio para ver los horarios disponibles.")


class AppointmentTests(AgendaTestBase):
    def setUp(self):
        super().setUp()
        self._create_week_schedule()
        self.client.force_login(self.user_a)
        self.create_url = reverse("agenda:appointment_create")

    def _post_data(self, **overrides):
        data = {
            "client": self.client_a.pk,
            "service": self.service_a.pk,
            "start_at": f"{self.future_day.isoformat()}T10:00",
            "price": "",
            "notes": "",
        }
        data.update(overrides)
        return data

    def test_create_prefills_client_from_query_param(self):
        response = self.client.get(self.create_url, {"cliente": self.client_a.pk})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["form"].initial["client"], self.client_a)

    def test_create_snapshots_service_data_and_copies_price(self):
        response = self.client.post(self.create_url, self._post_data())

        appointment = Appointment.objects.get(business=self.business_a)
        self.assertRedirects(
            response,
            reverse("agenda:appointment_detail", args=[appointment.pk]),
        )
        self.assertEqual(appointment.service_name, "Semi permanente")
        self.assertEqual(appointment.duration_minutes, 60)
        self.assertEqual(appointment.end_at, self._start_at(self.future_day, 11))
        self.assertEqual(appointment.price, Decimal("12000.00"))
        self.assertEqual(appointment.status, Appointment.STATUS_SCHEDULED)

    def test_create_keeps_explicit_zero_price(self):
        self.client.post(self.create_url, self._post_data(price="0"))

        appointment = Appointment.objects.get(business=self.business_a)
        self.assertEqual(appointment.price, Decimal("0.00"))

    def test_create_rejects_overlap(self):
        self._appointment(day=self.future_day, hour=10)

        response = self.client.post(
            self.create_url,
            self._post_data(start_at=f"{self.future_day.isoformat()}T10:30"),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Ya tenés un turno en ese horario.")
        self.assertEqual(Appointment.objects.filter(business=self.business_a).count(), 1)

    def test_create_rejects_outside_schedule(self):
        response = self.client.post(
            self.create_url,
            self._post_data(start_at=f"{self.future_day.isoformat()}T20:00"),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "El turno tiene que entrar completo dentro de un bloque de tu horario.",
        )
        self.assertFalse(Appointment.objects.filter(business=self.business_a).exists())

    def test_create_rejects_day_without_schedule(self):
        ScheduleBlock.objects.filter(
            business=self.business_a,
            weekday=self.future_day.weekday(),
        ).delete()

        response = self.client.post(self.create_url, self._post_data())

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Ese día no tenés horario de atención.")
        self.assertFalse(Appointment.objects.filter(business=self.business_a).exists())

    def test_create_rejects_day_off(self):
        TimeOff.objects.create(
            business=self.business_a,
            start_date=self.future_day,
            end_date=self.future_day,
        )

        response = self.client.post(self.create_url, self._post_data())

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Ese día está marcado como libre.")
        self.assertFalse(Appointment.objects.filter(business=self.business_a).exists())

    def test_create_rejects_client_from_another_business(self):
        response = self.client.post(
            self.create_url,
            self._post_data(client=self.client_b.pk),
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Appointment.objects.filter(business=self.business_a).exists())

    def test_create_rejects_service_from_another_business(self):
        response = self.client.post(
            self.create_url,
            self._post_data(service=self.service_b.pk),
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Appointment.objects.filter(business=self.business_a).exists())

    def test_create_prefills_date_service_and_time(self):
        response = self.client.get(
            self.create_url,
            {
                "fecha": self.future_day.isoformat(),
                "servicio": self.service_a.pk,
                "inicio": "10:00",
            },
        )

        self.assertEqual(response.status_code, 200)
        form = response.context["form"]
        self.assertEqual(form.initial["service"], self.service_a)
        self.assertEqual(form.initial["start_at"], self._start_at(self.future_day, 10))
        self.assertContains(response, "Nuevo turno")

    def test_inactive_client_and_service_are_not_offered_for_new_appointments(self):
        self.client_a.is_active = False
        self.client_a.save(update_fields=("is_active", "updated_at"))
        self.service_a.is_active = False
        self.service_a.save(update_fields=("is_active", "updated_at"))

        response = self.client.get(self.create_url)

        form = response.context["form"]
        self.assertNotIn(self.client_a, form.fields["client"].queryset)
        self.assertNotIn(self.service_a, form.fields["service"].queryset)

    def test_edit_reschedules_appointment(self):
        appointment = self._appointment(day=self.future_day, hour=10)

        response = self.client.post(
            reverse("agenda:appointment_edit", args=[appointment.pk]),
            self._post_data(start_at=f"{self.future_day.isoformat()}T12:00"),
        )

        self.assertRedirects(
            response,
            reverse("agenda:appointment_detail", args=[appointment.pk]),
        )
        appointment.refresh_from_db()
        self.assertEqual(appointment.start_at, self._start_at(self.future_day, 12))
        self.assertEqual(appointment.end_at, self._start_at(self.future_day, 13))

    def test_edit_form_renders_local_time(self):
        appointment = self._appointment(day=self.future_day, hour=10)

        response = self.client.get(reverse("agenda:appointment_edit", args=[appointment.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'value="{self.future_day.isoformat()}T10:00"')

    def test_edit_price_does_not_require_current_slot(self):
        appointment = self._appointment(day=self.future_day, hour=10)
        ScheduleBlock.objects.filter(
            business=self.business_a,
            weekday=self.future_day.weekday(),
        ).delete()

        response = self.client.post(
            reverse("agenda:appointment_edit", args=[appointment.pk]),
            self._post_data(price="15000"),
        )

        self.assertRedirects(
            response,
            reverse("agenda:appointment_detail", args=[appointment.pk]),
        )
        appointment.refresh_from_db()
        self.assertEqual(appointment.start_at, self._start_at(self.future_day, 10))
        self.assertEqual(appointment.price, Decimal("15000.00"))

    def test_edit_preserves_service_snapshot(self):
        appointment = self._appointment(day=self.future_day, hour=10)
        self.service_a.name = "Semi renombrado"
        self.service_a.duration_minutes = 120
        self.service_a.price = Decimal("20000.00")
        self.service_a.save(update_fields=("name", "duration_minutes", "price", "updated_at"))

        response = self.client.post(
            reverse("agenda:appointment_edit", args=[appointment.pk]),
            self._post_data(price="12000", notes="Nota actualizada"),
        )

        self.assertRedirects(
            response,
            reverse("agenda:appointment_detail", args=[appointment.pk]),
        )
        appointment.refresh_from_db()
        self.assertEqual(appointment.service_name, "Semi permanente")
        self.assertEqual(appointment.duration_minutes, 60)
        self.assertEqual(appointment.end_at, self._start_at(self.future_day, 11))
        self.assertEqual(appointment.notes, "Nota actualizada")

    def test_edit_still_validates_when_schedule_changes(self):
        appointment = self._appointment(day=self.future_day, hour=10)

        response = self.client.post(
            reverse("agenda:appointment_edit", args=[appointment.pk]),
            self._post_data(start_at=f"{self.future_day.isoformat()}T20:00"),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            "El turno tiene que entrar completo dentro de un bloque de tu horario.",
        )
        appointment.refresh_from_db()
        self.assertEqual(appointment.start_at, self._start_at(self.future_day, 10))

    def test_edit_rejects_overlap(self):
        appointment = self._appointment(day=self.future_day, hour=10)
        self._appointment(day=self.future_day, hour=12)

        response = self.client.post(
            reverse("agenda:appointment_edit", args=[appointment.pk]),
            self._post_data(start_at=f"{self.future_day.isoformat()}T12:00"),
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Ya tenés un turno en ese horario.")
        appointment.refresh_from_db()
        self.assertEqual(appointment.start_at, self._start_at(self.future_day, 10))

    def test_detail_is_scoped_and_includes_reminder(self):
        appointment = self._appointment(day=self.future_day, hour=10)
        other_appointment = self._appointment(
            day=self.future_day,
            hour=10,
            business=self.business_b,
            client=self.client_b,
            service=self.service_b,
        )

        response = self.client.get(reverse("agenda:appointment_detail", args=[appointment.pk]))
        other_response = self.client.get(
            reverse("agenda:appointment_detail", args=[other_appointment.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Cliente A")
        self.assertContains(response, "Hola Cliente A")
        self.assertContains(response, "Semi permanente")
        self.assertContains(response, "10:00")
        self.assertNotContains(response, "13:00")
        self.assertEqual(other_response.status_code, 404)

    def test_edit_is_scoped_to_business(self):
        other_appointment = self._appointment(
            day=self.future_day,
            hour=10,
            business=self.business_b,
            client=self.client_b,
            service=self.service_b,
        )

        response = self.client.get(reverse("agenda:appointment_edit", args=[other_appointment.pk]))

        self.assertEqual(response.status_code, 404)


class AppointmentStatusTests(AgendaTestBase):
    def setUp(self):
        super().setUp()
        self._create_week_schedule()
        self.client.force_login(self.user_a)

    def test_complete_changes_status_and_redirects_to_detail(self):
        appointment = self._appointment(day=self.future_day, hour=10)

        response = self.client.post(reverse("agenda:appointment_complete", args=[appointment.pk]))

        self.assertRedirects(
            response,
            reverse("agenda:appointment_detail", args=[appointment.pk]),
        )
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.STATUS_COMPLETED)

    def test_cancel_and_reopen(self):
        appointment = self._appointment(day=self.future_day, hour=10)

        self.client.post(reverse("agenda:appointment_cancel", args=[appointment.pk]))
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.STATUS_CANCELLED)

        self.client.post(reverse("agenda:appointment_reopen", args=[appointment.pk]))
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.STATUS_SCHEDULED)

    def test_no_show_and_reopen(self):
        appointment = self._appointment(day=self.future_day, hour=10)

        self.client.post(reverse("agenda:appointment_no_show", args=[appointment.pk]))
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.STATUS_NO_SHOW)

        self.client.post(reverse("agenda:appointment_reopen", args=[appointment.pk]))
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.STATUS_SCHEDULED)

    def test_reopen_fails_if_slot_was_taken(self):
        appointment = self._appointment(day=self.future_day, hour=10)
        self.client.post(reverse("agenda:appointment_cancel", args=[appointment.pk]))
        self._appointment(day=self.future_day, hour=10)

        response = self.client.post(reverse("agenda:appointment_reopen", args=[appointment.pk]))

        self.assertRedirects(
            response,
            reverse("agenda:appointment_detail", args=[appointment.pk]),
        )
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.STATUS_CANCELLED)

    def test_completed_appointment_cannot_be_reopened(self):
        appointment = self._appointment(
            day=self.future_day,
            hour=10,
            status=Appointment.STATUS_COMPLETED,
        )

        response = self.client.post(reverse("agenda:appointment_reopen", args=[appointment.pk]))

        self.assertRedirects(
            response,
            reverse("agenda:appointment_detail", args=[appointment.pk]),
        )
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.STATUS_COMPLETED)

    def test_status_actions_are_scoped_to_business(self):
        other_appointment = self._appointment(
            day=self.future_day,
            hour=10,
            business=self.business_b,
            client=self.client_b,
            service=self.service_b,
        )

        response = self.client.post(
            reverse("agenda:appointment_complete", args=[other_appointment.pk])
        )

        self.assertEqual(response.status_code, 404)
        other_appointment.refresh_from_db()
        self.assertEqual(other_appointment.status, Appointment.STATUS_SCHEDULED)

    def test_status_actions_reject_get(self):
        appointment = self._appointment(day=self.future_day, hour=10)

        response = self.client.get(reverse("agenda:appointment_complete", args=[appointment.pk]))

        self.assertEqual(response.status_code, 405)


class CalendarTests(AgendaTestBase):
    def setUp(self):
        super().setUp()
        self._create_week_schedule()
        self.client.force_login(self.user_a)

    def test_week_shows_only_own_appointments(self):
        own = self._appointment(day=self.future_day, hour=10)
        self._appointment(
            day=self.future_day,
            hour=12,
            business=self.business_b,
            client=self.client_b,
            service=self.service_b,
        )

        response = self.client.get(
            reverse("agenda:week"),
            {"semana": self.future_day.isoformat()},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, own.client.name)
        self.assertNotContains(response, "Cliente B")
        self.assertContains(response, "1 turno")

    def test_week_does_not_count_cancelled_appointments(self):
        self._appointment(
            day=self.future_day,
            hour=10,
            status=Appointment.STATUS_CANCELLED,
        )

        response = self.client.get(
            reverse("agenda:week"),
            {"semana": self.future_day.isoformat()},
        )

        self.assertEqual(response.context["appointment_count"], 0)

    def test_day_shows_appointments_and_availability(self):
        appointment = self._appointment(day=self.future_day, hour=10)

        response = self.client.get(
            reverse("agenda:day"),
            {"fecha": self.future_day.isoformat()},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, appointment.client.name)
        self.assertContains(response, "Horarios libres")
        self.assertContains(response, "Turnos de 60 min")

    def test_day_shows_actionable_timeline_with_quick_payment(self):
        appointment = self._appointment(day=self.future_day, hour=10)
        self._payment(appointment, Decimal("5000.00"), Appointment.PAYMENT_METHOD_TRANSFER)

        response = self.client.get(
            reverse("agenda:day"),
            {"fecha": self.future_day.isoformat()},
        )

        self.assertContains(response, f'id="appointment-card-{appointment.pk}"')
        self.assertContains(response, "Cobro rápido")
        self.assertContains(response, "faltan")
        self.assertContains(
            response, 'hx-post="%s"' % reverse("agenda:appointment_complete", args=[appointment.pk])
        )
        self.assertContains(response, 'hx-confirm="¿Cancelar este turno?')
        card = response.context["appointment_cards"][0]
        self.assertEqual(card["payment_form"].initial["amount"], Decimal("7000.00"))
        self.assertEqual(
            card["payment_form"].initial["method"],
            Appointment.PAYMENT_METHOD_TRANSFER,
        )

    def test_htmx_status_change_returns_only_the_updated_card(self):
        appointment = self._appointment(day=self.future_day, hour=10)

        response = self.client.post(
            reverse("agenda:appointment_complete", args=[appointment.pk]),
            HTTP_HX_REQUEST="true",
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'id="appointment-card-{appointment.pk}"')
        self.assertContains(response, "Estado del turno actualizado.")
        self.assertContains(response, "Completado")
        self.assertNotContains(response, "Horarios libres")
        appointment.refresh_from_db()
        self.assertEqual(appointment.status, Appointment.STATUS_COMPLETED)

    def test_day_is_scoped_to_business(self):
        own = self._appointment(day=self.future_day, hour=10)
        self._appointment(
            day=self.future_day,
            hour=12,
            business=self.business_b,
            client=self.client_b,
            service=self.service_b,
        )

        response = self.client.get(
            reverse("agenda:day"),
            {"fecha": self.future_day.isoformat()},
        )

        self.assertContains(response, own.client.name)
        self.assertNotContains(response, "Cliente B")

    def test_week_handles_invalid_week(self):
        for value in ("no-es-fecha", "2026-13-01", "2026-02-31"):
            with self.subTest(value=value):
                response = self.client.get(
                    reverse("agenda:week"),
                    {"semana": value},
                )

                self.assertEqual(response.status_code, 200)

    def test_day_handles_invalid_date(self):
        for value in ("no-es-fecha", "2026-13-01", "2026-02-31"):
            with self.subTest(value=value):
                response = self.client.get(
                    reverse("agenda:day"),
                    {"fecha": value},
                )

                self.assertEqual(response.status_code, 200)

    def test_availability_handles_invalid_date(self):
        response = self.client.get(
            reverse("agenda:availability"),
            {"fecha": "2026-13-01", "servicio": self.service_a.pk},
        )

        self.assertEqual(response.status_code, 200)


class ReminderTests(AgendaTestBase):
    def setUp(self):
        super().setUp()
        self._create_week_schedule()
        self.client.force_login(self.user_a)
        self.tomorrow = self.today + timedelta(days=1)

    def test_reminders_default_to_tomorrow_and_list_scheduled_only(self):
        pending = self._appointment(day=self.tomorrow, hour=10)
        reminded = self._appointment(
            day=self.tomorrow,
            hour=12,
            reminded_at=timezone.now(),
        )
        self._appointment(
            day=self.tomorrow,
            hour=14,
            status=Appointment.STATUS_COMPLETED,
        )
        self._appointment(
            day=self.tomorrow,
            hour=16,
            status=Appointment.STATUS_CANCELLED,
        )
        other_business = self._appointment(
            day=self.tomorrow,
            hour=10,
            business=self.business_b,
            client=self.client_b,
            service=self.service_b,
        )

        response = self.client.get(reverse("agenda:reminders"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["selected_date"], self.tomorrow)
        self.assertEqual(
            list(response.context["appointments"]),
            [pending, reminded],
        )
        self.assertEqual(response.context["pending_count"], 1)
        self.assertEqual(response.context["reminded_count"], 1)
        self.assertContains(response, pending.client.name)
        self.assertNotContains(response, other_business.client.name)
        self.assertContains(response, "Pendiente")
        self.assertContains(response, "Recordado")

    def test_reminders_filter_by_date_and_ignore_invalid_date(self):
        target_day = self.today + timedelta(days=5)
        appointment = self._appointment(day=target_day, hour=11)

        response = self.client.get(
            reverse("agenda:reminders"),
            {"fecha": target_day.isoformat()},
        )

        self.assertEqual(response.context["selected_date"], target_day)
        self.assertContains(response, appointment.client.name)

        response = self.client.get(
            reverse("agenda:reminders"),
            {"fecha": "no-es-fecha"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["selected_date"], self.tomorrow)

    def test_reminder_text_and_whatsapp_link_use_client_and_business_data(self):
        self.business_a.whatsapp = "11 4444 5555"
        self.business_a.save(update_fields=("whatsapp", "updated_at"))
        appointment = self._appointment(day=self.tomorrow, hour=10)

        text = appointment.reminder_text

        self.assertIn("Hola Cliente A", text)
        self.assertIn("Semi permanente", text)
        self.assertIn("Agenda A", text)
        self.assertIn("11 4444 5555", text)
        self.assertTrue(
            appointment.whatsapp_reminder_url.startswith("https://wa.me/5491155551111?text=")
        )
        self.assertIn("Hola%20Cliente%20A", appointment.whatsapp_reminder_url)

        self.client_a.phone = ""
        self.client_a.save(update_fields=("phone", "updated_at"))
        appointment.refresh_from_db()

        self.assertEqual(appointment.whatsapp_reminder_url, "")

    def test_mark_reminded_toggles_and_redirects(self):
        appointment = self._appointment(day=self.tomorrow, hour=10)
        url = reverse("agenda:appointment_reminded", args=[appointment.pk])

        response = self.client.post(url)

        self.assertRedirects(
            response,
            reverse("agenda:appointment_detail", args=[appointment.pk]),
        )
        appointment.refresh_from_db()
        self.assertIsNotNone(appointment.reminded_at)
        self.assertTrue(appointment.is_reminded)

        response = self.client.post(
            url,
            {"next": reverse("agenda:reminders")},
        )

        self.assertRedirects(response, reverse("agenda:reminders"))
        appointment.refresh_from_db()
        self.assertIsNone(appointment.reminded_at)

    def test_mark_reminded_rejects_unsafe_next_url(self):
        appointment = self._appointment(day=self.tomorrow, hour=10)

        response = self.client.post(
            reverse("agenda:appointment_reminded", args=[appointment.pk]),
            {"next": "https://example.com/phishing"},
        )

        self.assertRedirects(
            response,
            reverse("agenda:appointment_detail", args=[appointment.pk]),
        )

    def test_mark_all_reminders_marks_only_pending_for_selected_day_and_business(self):
        pending = self._appointment(day=self.tomorrow, hour=10)
        already_reminded = self._appointment(
            day=self.tomorrow,
            hour=12,
            reminded_at=timezone.now(),
        )
        already_reminded_at = already_reminded.reminded_at
        other_day = self._appointment(day=self.tomorrow + timedelta(days=1), hour=10)
        other_business = self._appointment(
            day=self.tomorrow,
            hour=10,
            business=self.business_b,
            client=self.client_b,
            service=self.service_b,
        )

        response = self.client.post(
            reverse("agenda:reminders_mark_all"),
            {"fecha": self.tomorrow.isoformat()},
        )

        self.assertRedirects(
            response,
            f"{reverse('agenda:reminders')}?fecha={self.tomorrow.isoformat()}",
        )
        pending.refresh_from_db()
        already_reminded.refresh_from_db()
        other_day.refresh_from_db()
        other_business.refresh_from_db()
        self.assertIsNotNone(pending.reminded_at)
        self.assertEqual(already_reminded.reminded_at, already_reminded_at)
        self.assertIsNone(other_day.reminded_at)
        self.assertIsNone(other_business.reminded_at)

    def test_mark_all_reminders_is_post_only(self):
        response = self.client.get(reverse("agenda:reminders_mark_all"))

        self.assertEqual(response.status_code, 405)

    def test_reminder_action_is_scoped_and_post_only(self):
        appointment = self._appointment(day=self.tomorrow, hour=10)
        other_appointment = self._appointment(
            day=self.tomorrow,
            hour=10,
            business=self.business_b,
            client=self.client_b,
            service=self.service_b,
        )

        response = self.client.get(reverse("agenda:appointment_reminded", args=[appointment.pk]))
        other_response = self.client.post(
            reverse("agenda:appointment_reminded", args=[other_appointment.pk])
        )

        self.assertEqual(response.status_code, 405)
        self.assertEqual(other_response.status_code, 404)
        other_appointment.refresh_from_db()
        self.assertIsNone(other_appointment.reminded_at)

    def test_rescheduling_clears_reminded_at(self):
        appointment = self._appointment(
            day=self.tomorrow,
            hour=10,
            reminded_at=timezone.now(),
        )
        new_day = self.tomorrow + timedelta(days=1)

        response = self.client.post(
            reverse("agenda:appointment_edit", args=[appointment.pk]),
            {
                "client": self.client_a.pk,
                "service": self.service_a.pk,
                "start_at": f"{new_day.isoformat()}T10:00",
                "price": "",
                "notes": "",
            },
        )

        self.assertRedirects(
            response,
            reverse("agenda:appointment_detail", args=[appointment.pk]),
        )
        appointment.refresh_from_db()
        self.assertEqual(appointment.start_at, self._start_at(new_day, 10))
        self.assertIsNone(appointment.reminded_at)

    def test_editing_notes_keeps_reminded_at(self):
        reminded_at = timezone.now()
        appointment = self._appointment(
            day=self.tomorrow,
            hour=10,
            reminded_at=reminded_at,
        )

        response = self.client.post(
            reverse("agenda:appointment_edit", args=[appointment.pk]),
            {
                "client": self.client_a.pk,
                "service": self.service_a.pk,
                "start_at": f"{self.tomorrow.isoformat()}T10:00",
                "price": "",
                "notes": "Nota que no cambia el mensaje.",
            },
        )

        self.assertRedirects(
            response,
            reverse("agenda:appointment_detail", args=[appointment.pk]),
        )
        appointment.refresh_from_db()
        self.assertEqual(appointment.reminded_at, reminded_at)
        self.assertEqual(appointment.notes, "Nota que no cambia el mensaje.")

    def test_reminders_show_email_preview_and_manual_channel(self):
        self.client_a.email = "clienta@example.com"
        self.client_a.save(update_fields=("email", "updated_at"))
        appointment = self._appointment(day=self.tomorrow, hour=10)
        self.client.post(reverse("agenda:appointment_reminded", args=[appointment.pk]))

        response = self.client.get(reverse("agenda:reminders"))

        self.assertContains(response, "Asunto: Recordatorio de turno en Agenda A")
        self.assertContains(response, "clienta@example.com")
        self.assertContains(response, "Manual")
        self.assertContains(response, "Reenviar email")

    def test_resend_reminder_sends_email_and_marks_channel(self):
        mail.outbox = []
        self.client_a.email = "clienta@example.com"
        self.client_a.save(update_fields=("email", "updated_at"))
        appointment = self._appointment(day=self.tomorrow, hour=10)

        response = self.client.post(reverse("agenda:reminder_resend", args=[appointment.pk]))

        self.assertRedirects(
            response,
            f"{reverse('agenda:reminders')}?fecha={self.tomorrow.isoformat()}",
        )
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["clienta@example.com"])
        self.assertEqual(mail.outbox[0].subject, appointment.reminder_email_subject)
        self.assertEqual(mail.outbox[0].body, appointment.reminder_text)
        appointment.refresh_from_db()
        self.assertIsNotNone(appointment.reminded_at)
        self.assertEqual(appointment.reminder_channel, Appointment.REMINDER_CHANNEL_EMAIL)

    def test_resend_without_email_does_not_send(self):
        mail.outbox = []
        appointment = self._appointment(day=self.tomorrow, hour=10)

        response = self.client.post(
            reverse("agenda:reminder_resend", args=[appointment.pk]),
            follow=True,
        )

        self.assertContains(response, "Ese cliente no tiene email cargado.")
        self.assertEqual(len(mail.outbox), 0)
        appointment.refresh_from_db()
        self.assertIsNone(appointment.reminded_at)

    def test_resend_is_scoped_and_post_only(self):
        other_appointment = self._appointment(
            day=self.tomorrow,
            hour=10,
            business=self.business_b,
            client=self.client_b,
            service=self.service_b,
        )
        url = reverse("agenda:reminder_resend", args=[other_appointment.pk])

        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url).status_code, 404)


class PaymentTests(AgendaTestBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.user_a)

    def _post_payment(
        self,
        appointment,
        amount="5000",
        method=Appointment.PAYMENT_METHOD_CASH,
        note="",
        follow=False,
    ):
        return self.client.post(
            reverse("agenda:appointment_payment", args=[appointment.pk]),
            {"amount": amount, "method": method, "note": note},
            follow=follow,
        )

    def test_register_partial_payment(self):
        appointment = self._appointment(day=self.future_day, hour=10)

        response = self._post_payment(appointment, amount="5000")

        self.assertRedirects(
            response,
            reverse("agenda:appointment_detail", args=[appointment.pk]),
        )
        payment = appointment.payments.get()
        self.assertEqual(payment.amount, Decimal("5000.00"))
        self.assertEqual(payment.method, Appointment.PAYMENT_METHOD_CASH)
        self.assertEqual(payment.kind, Payment.KIND_DEPOSIT)
        self.assertEqual(appointment.paid_total, Decimal("5000.00"))
        self.assertEqual(appointment.payment_status_key, "deposit")
        self.assertEqual(appointment.payment_status_label, "Seña")

    def test_register_full_payment(self):
        appointment = self._appointment(day=self.future_day, hour=10)

        response = self._post_payment(
            appointment,
            amount="12000",
            method=Appointment.PAYMENT_METHOD_TRANSFER,
        )

        self.assertRedirects(
            response,
            reverse("agenda:appointment_detail", args=[appointment.pk]),
        )
        payment = appointment.payments.get()
        self.assertEqual(payment.amount, Decimal("12000.00"))
        self.assertEqual(payment.kind, Payment.KIND_PAYMENT)
        self.assertEqual(appointment.paid_total, Decimal("12000.00"))
        self.assertEqual(appointment.payment_status_key, "paid")
        self.assertEqual(appointment.payment_status_label, "Pagado")

    def test_payment_requires_method_when_amount_is_present(self):
        appointment = self._appointment(day=self.future_day, hour=10)

        response = self._post_payment(appointment, amount="5000", method="", follow=True)

        self.assertContains(response, "Elegí cómo se pagó.")
        self.assertEqual(appointment.payments.count(), 0)

    def test_payment_requires_amount_when_method_is_present(self):
        appointment = self._appointment(day=self.future_day, hour=10)

        response = self._post_payment(appointment, amount="", follow=True)

        self.assertContains(response, "Ingresá el monto cobrado.")
        self.assertEqual(appointment.payments.count(), 0)

    def test_payment_cannot_exceed_pending_balance(self):
        appointment = self._appointment(day=self.future_day, hour=10)

        response = self._post_payment(appointment, amount="15000", follow=True)

        self.assertContains(response, "El monto supera el saldo pendiente del turno.")
        self.assertEqual(appointment.payments.count(), 0)

    def test_payments_are_added_up_and_keep_their_note(self):
        appointment = self._appointment(day=self.future_day, hour=10)

        self._post_payment(appointment, amount="5000")
        self._post_payment(
            appointment,
            amount="3000",
            method=Appointment.PAYMENT_METHOD_TRANSFER,
            note="saldo",
        )

        self.assertEqual(appointment.payments.count(), 2)
        self.assertEqual(appointment.paid_total, Decimal("8000.00"))
        self.assertEqual(appointment.payment_status_key, "deposit")
        balance = appointment.payments.get(note="saldo")
        self.assertEqual(balance.kind, Payment.KIND_BALANCE)

    def test_htmx_quick_payment_returns_card_with_feedback(self):
        appointment = self._appointment(day=self.future_day, hour=10)

        response = self.client.post(
            reverse("agenda:appointment_payment", args=[appointment.pk]),
            {"amount": "5000", "method": Appointment.PAYMENT_METHOD_CASH},
            HTTP_HX_REQUEST="true",
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'id="appointment-card-{appointment.pk}"')
        self.assertContains(response, "Cobro registrado.")
        self.assertContains(response, "Seña")
        self.assertNotContains(response, "Horarios libres")
        self.assertEqual(appointment.paid_total, Decimal("5000.00"))

    def test_htmx_quick_payment_shows_validation_in_the_card(self):
        appointment = self._appointment(day=self.future_day, hour=10)

        response = self.client.post(
            reverse("agenda:appointment_payment", args=[appointment.pk]),
            {"amount": "15000", "method": Appointment.PAYMENT_METHOD_CASH},
            HTTP_HX_REQUEST="true",
        )

        self.assertContains(response, "El monto supera el saldo pendiente del turno.")
        self.assertEqual(appointment.payments.count(), 0)

    def test_htmx_void_shows_audit_in_the_card(self):
        appointment = self._appointment(day=self.future_day, hour=10)
        payment = self._payment(appointment, Decimal("5000.00"))

        response = self._post_void(appointment, payment)
        self.assertRedirects(
            response,
            reverse("agenda:appointment_detail", args=[appointment.pk]),
        )

        response = self.client.post(
            reverse("agenda:payment_void", args=[appointment.pk, payment.pk]),
            {"reason": "anulada desde la grilla"},
            HTTP_HX_REQUEST="true",
        )

        self.assertContains(response, "Ese cobro ya estaba anulado.")
        self.assertContains(response, "Anulado por")
        self.assertNotContains(response, "Horarios libres")

    def test_payment_action_is_scoped_and_post_only(self):
        appointment = self._appointment(day=self.future_day, hour=10)
        other_appointment = self._appointment(
            day=self.future_day,
            hour=10,
            business=self.business_b,
            client=self.client_b,
            service=self.service_b,
        )

        get_response = self.client.get(reverse("agenda:appointment_payment", args=[appointment.pk]))
        other_response = self._post_payment(other_appointment, amount="1000")

        self.assertEqual(get_response.status_code, 405)
        self.assertEqual(other_response.status_code, 404)
        self.assertEqual(other_appointment.payments.count(), 0)

    def test_payment_status_for_zero_amount_and_missing_price(self):
        appointment = self._appointment(day=self.future_day, hour=10, price=None)
        self.assertEqual(appointment.payment_status_key, "pending")
        self.assertEqual(appointment.payment_status_label, "Pendiente")

        self._payment(appointment, Decimal("1000.00"))
        self.assertEqual(appointment.payment_status_key, "deposit")

        unsaved = Appointment(price=None)
        self.assertEqual(unsaved.paid_total, Decimal("0.00"))

    def _post_void(self, appointment, payment, reason="se cargó dos veces", follow=False):
        return self.client.post(
            reverse("agenda:payment_void", args=[appointment.pk, payment.pk]),
            {"reason": reason},
            follow=follow,
        )

    def test_void_payment_keeps_history_and_frees_balance(self):
        appointment = self._appointment(day=self.future_day, hour=10)
        payment = self._payment(appointment, Decimal("5000.00"))

        response = self._post_void(appointment, payment)

        self.assertRedirects(
            response,
            reverse("agenda:appointment_detail", args=[appointment.pk]),
        )
        payment.refresh_from_db()
        self.assertTrue(payment.is_void)
        self.assertEqual(payment.voided_by, self.user_a)
        self.assertEqual(payment.voided_by_email, self.user_a.email)
        self.assertIsNotNone(payment.voided_at)
        self.assertEqual(payment.void_reason, "se cargó dos veces")
        self.assertEqual(appointment.payments.count(), 1)
        self.assertEqual(appointment.paid_total, Decimal("0.00"))
        self.assertEqual(appointment.payment_status_key, "unregistered")
        self.assertEqual(appointment.payment_methods_display, "")
        self.assertEqual(appointment.balance_due, Decimal("12000.00"))

        self._post_payment(appointment, amount="5000")
        self.assertEqual(appointment.paid_total, Decimal("5000.00"))
        self.assertEqual(appointment.payments.count(), 2)

    def test_void_requires_reason_and_preserves_payment(self):
        appointment = self._appointment(day=self.future_day, hour=10)
        payment = self._payment(appointment, Decimal("5000.00"))

        response = self._post_void(appointment, payment, reason="", follow=True)

        self.assertContains(response, "Ingresá el motivo de la anulación.")
        payment.refresh_from_db()
        self.assertFalse(payment.is_void)
        self.assertEqual(appointment.paid_total, Decimal("5000.00"))

    def test_void_cannot_be_repeated(self):
        appointment = self._appointment(day=self.future_day, hour=10)
        payment = self._payment(appointment, Decimal("5000.00"))
        self._post_void(appointment, payment)
        payment.refresh_from_db()
        voided_at = payment.voided_at

        response = self._post_void(appointment, payment, follow=True)

        self.assertContains(response, "Ese cobro ya estaba anulado.")
        payment.refresh_from_db()
        self.assertEqual(payment.voided_at, voided_at)

    def test_void_is_scoped_to_appointment_and_post_only(self):
        appointment = self._appointment(day=self.future_day, hour=10)
        payment = self._payment(appointment, Decimal("5000.00"))
        other_appointment = self._appointment(
            day=self.future_day,
            hour=11,
            business=self.business_b,
            client=self.client_b,
            service=self.service_b,
        )
        other_payment = self._payment(other_appointment, Decimal("1000.00"))

        get_response = self.client.get(
            reverse("agenda:payment_void", args=[appointment.pk, payment.pk])
        )
        foreign_response = self._post_void(other_appointment, other_payment)
        mismatched_response = self._post_void(other_appointment, payment)

        self.assertEqual(get_response.status_code, 405)
        self.assertEqual(foreign_response.status_code, 404)
        self.assertEqual(mismatched_response.status_code, 404)
        payment.refresh_from_db()
        other_payment.refresh_from_db()
        self.assertFalse(payment.is_void)
        self.assertFalse(other_payment.is_void)

    def test_voided_payment_is_not_shown_as_active_in_detail(self):
        appointment = self._appointment(day=self.future_day, hour=10)
        payment = self._payment(appointment, Decimal("5000.00"), note="seña por error")
        self._post_void(appointment, payment, reason="cargada por error")

        response = self.client.get(reverse("agenda:appointment_detail", args=[appointment.pk]))

        self.assertContains(response, "Anulado")
        self.assertContains(response, "cargada por error")
        self.assertContains(response, "Sin cobro registrado")
        self.assertNotContains(
            response,
            reverse("agenda:payment_void", args=[appointment.pk, payment.pk]),
        )


class IncomeTests(AgendaTestBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.user_a)

    def test_income_counts_only_completed_appointments_with_price(self):
        self._appointment(
            day=self.today,
            hour=9,
            status=Appointment.STATUS_COMPLETED,
            price=Decimal("10000.00"),
        )
        self._appointment(
            day=self.today,
            hour=11,
            status=Appointment.STATUS_COMPLETED,
            price=None,
        )
        self._appointment(
            day=self.today,
            hour=12,
            status=Appointment.STATUS_CANCELLED,
            price=Decimal("5000.00"),
        )
        self._appointment(
            day=self.today,
            hour=13,
            status=Appointment.STATUS_NO_SHOW,
            price=Decimal("3000.00"),
        )
        other_business = self._appointment(
            day=self.today,
            hour=14,
            status=Appointment.STATUS_COMPLETED,
            price=Decimal("99000.00"),
            business=self.business_b,
            client=self.client_b,
            service=self.service_b,
        )

        response = self.client.get(reverse("agenda:income"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["completed_count"], 2)
        self.assertEqual(response.context["income_total"], Decimal("10000.00"))
        self.assertEqual(response.context["average_ticket"], Decimal("10000.00"))
        self.assertEqual(response.context["missing_price_count"], 1)
        self.assertEqual(response.context["cancelled_count"], 1)
        self.assertEqual(response.context["no_show_count"], 1)
        self.assertNotIn(
            other_business,
            list(response.context["completed_list"]),
        )
        self.assertContains(response, "$10.000")

    def test_income_with_no_completed_appointments(self):
        response = self.client.get(reverse("agenda:income"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["completed_count"], 0)
        self.assertEqual(response.context["income_total"], Decimal("0.00"))
        self.assertContains(response, "No hay turnos completados")

    def test_income_shows_occupancy_and_no_show_rate(self):
        self._create_week_schedule()
        self._appointment(
            day=self.today,
            hour=9,
            status=Appointment.STATUS_COMPLETED,
        )
        self._appointment(
            day=self.today,
            hour=11,
            status=Appointment.STATUS_NO_SHOW,
        )

        response = self.client.get(reverse("agenda:income"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["booked_minutes"], 120)
        self.assertEqual(response.context["no_show_rate"], 50.0)
        self.assertContains(response, "Ocupación")
        self.assertContains(response, "Tasa de ausencias")
        self.assertContains(response, "50,0%")

    def test_income_handles_invalid_month(self):
        for value in ("invalido", "2026-13", "2026-02-31"):
            with self.subTest(value=value):
                response = self.client.get(
                    reverse("agenda:income"),
                    {"mes": value},
                )

                self.assertEqual(response.status_code, 200)

    def test_income_reports_collected_and_pending_amounts(self):
        partial = self._appointment(
            day=self.today,
            hour=9,
            status=Appointment.STATUS_COMPLETED,
            price=Decimal("10000.00"),
        )
        self._payment(partial, Decimal("6000.00"), Appointment.PAYMENT_METHOD_TRANSFER)
        paid = self._appointment(
            day=self.today,
            hour=11,
            status=Appointment.STATUS_COMPLETED,
            price=Decimal("8000.00"),
        )
        self._payment(paid, Decimal("8000.00"), Appointment.PAYMENT_METHOD_CASH)
        no_price = self._appointment(
            day=self.today,
            hour=13,
            status=Appointment.STATUS_COMPLETED,
            price=None,
        )
        self._payment(no_price, Decimal("2000.00"), Appointment.PAYMENT_METHOD_OTHER)
        cancelled = self._appointment(
            day=self.today,
            hour=15,
            status=Appointment.STATUS_CANCELLED,
            price=Decimal("5000.00"),
        )
        self._payment(cancelled, Decimal("5000.00"), Appointment.PAYMENT_METHOD_CASH)

        response = self.client.get(reverse("agenda:income"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["collected_total"], Decimal("16000.00"))
        self.assertEqual(
            response.context["pending_collection_total"],
            Decimal("4000.00"),
        )
        self.assertContains(response, "Cobrado")
        self.assertContains(response, "Por cobrar")
        self.assertContains(response, "$16.000")
        self.assertContains(response, "$4.000")
        self.assertContains(response, "Transferencia")
        self.assertContains(response, "Sin precio")

    def test_income_ignores_voided_payments(self):
        appointment = self._appointment(
            day=self.today,
            hour=9,
            status=Appointment.STATUS_COMPLETED,
            price=Decimal("10000.00"),
        )
        payment = self._payment(appointment, Decimal("10000.00"))
        self.client.post(
            reverse("agenda:payment_void", args=[appointment.pk, payment.pk]),
            {"reason": "pago acreditado dos veces"},
        )

        response = self.client.get(reverse("agenda:income"))

        self.assertEqual(response.context["collected_total"], Decimal("0.00"))
        self.assertEqual(
            response.context["pending_collection_total"],
            Decimal("10000.00"),
        )
        self.assertContains(response, "Por cobrar")


class ReminderCommandTests(AgendaTestBase):
    def setUp(self):
        super().setUp()
        self.client_a.email = "clienta@example.com"
        self.client_a.save(update_fields=("email", "updated_at"))
        self.tomorrow = self.today + timedelta(days=1)
        mail.outbox = []

    def test_dry_run_does_not_send_or_mark(self):
        appointment = self._appointment(day=self.tomorrow, hour=10)
        output = StringIO()

        call_command("send_appointment_reminders", dry_run=True, stdout=output)

        self.assertEqual(len(mail.outbox), 0)
        appointment.refresh_from_db()
        self.assertIsNone(appointment.reminded_at)
        self.assertIn("[simulación]", output.getvalue())
        self.assertIn(appointment.reminder_text, output.getvalue())

    def test_sends_tomorrow_reminders_and_marks_them_once(self):
        appointment = self._appointment(day=self.tomorrow, hour=10)
        output = StringIO()

        call_command("send_appointment_reminders", stdout=output)

        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["clienta@example.com"])
        self.assertIn(self.business_a.name, message.subject)
        self.assertEqual(message.body, appointment.reminder_text)
        appointment.refresh_from_db()
        self.assertIsNotNone(appointment.reminded_at)
        self.assertIn("1 enviados", output.getvalue())

        call_command("send_appointment_reminders", stdout=StringIO())
        self.assertEqual(len(mail.outbox), 1)

    def test_skips_without_email_wrong_day_status_and_already_reminded(self):
        no_email = Client.objects.create(
            business=self.business_a,
            name="Sin email",
            email="",
        )
        self._appointment(day=self.tomorrow, hour=9, client=no_email)
        self._appointment(
            day=self.tomorrow,
            hour=10,
            status=Appointment.STATUS_CANCELLED,
        )
        self._appointment(day=self.today, hour=11)
        reminded_at = timezone.now()
        already = self._appointment(
            day=self.tomorrow,
            hour=12,
            reminded_at=reminded_at,
        )

        call_command("send_appointment_reminders", stdout=StringIO())

        self.assertEqual(len(mail.outbox), 0)
        already.refresh_from_db()
        self.assertEqual(already.reminded_at, reminded_at)

    def test_days_selects_the_target_day(self):
        today_appointment = self._appointment(day=self.today, hour=9)
        in_two_days = self._appointment(day=self.today + timedelta(days=2), hour=10)

        call_command("send_appointment_reminders", days=0, stdout=StringIO())

        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(today_appointment.service_name, mail.outbox[0].body)
        today_appointment.refresh_from_db()
        in_two_days.refresh_from_db()
        self.assertIsNotNone(today_appointment.reminded_at)
        self.assertIsNone(in_two_days.reminded_at)

        call_command("send_appointment_reminders", days=2, stdout=StringIO())
        self.assertEqual(len(mail.outbox), 2)
        in_two_days.refresh_from_db()
        self.assertIsNotNone(in_two_days.reminded_at)

    def test_rejects_negative_days(self):
        with self.assertRaises(CommandError):
            call_command("send_appointment_reminders", days=-1, stdout=StringIO())

    def test_failed_send_keeps_appointment_pending(self):
        appointment = self._appointment(day=self.tomorrow, hour=10)
        output = StringIO()
        errors = StringIO()

        with patch(
            "agenda.reminders.send_mail",
            side_effect=SMTPException("SMTP caído"),
        ):
            call_command(
                "send_appointment_reminders",
                stdout=output,
                stderr=errors,
            )

        appointment.refresh_from_db()
        self.assertIsNone(appointment.reminded_at)
        self.assertIn("SMTP caído", errors.getvalue())
        self.assertIn("1 fallidos", output.getvalue())


class ConfirmationAndAgendaFilterTests(AgendaTestBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.user_a)

    def test_confirmation_updates_status_and_shows_badge(self):
        appointment = self._appointment(day=self.today, hour=9)

        response = self.client.post(
            reverse("agenda:appointment_confirmation", args=[appointment.pk]),
            {"confirmacion": Appointment.CONFIRMATION_CONFIRMED},
        )

        self.assertRedirects(
            response,
            reverse("agenda:appointment_detail", args=[appointment.pk]),
        )
        appointment.refresh_from_db()
        self.assertEqual(appointment.confirmation_status, Appointment.CONFIRMATION_CONFIRMED)

        detail = self.client.get(reverse("agenda:appointment_detail", args=[appointment.pk]))
        self.assertContains(detail, "Confirmada")
        self.assertContains(detail, "Pedir confirmación por WhatsApp")

    def test_confirmation_ignores_unknown_value(self):
        appointment = self._appointment(day=self.today, hour=9)

        self.client.post(
            reverse("agenda:appointment_confirmation", args=[appointment.pk]),
            {"confirmacion": "inventado"},
        )

        appointment.refresh_from_db()
        self.assertEqual(appointment.confirmation_status, Appointment.CONFIRMATION_PENDING)

    def test_confirmation_is_scoped_to_own_business(self):
        other = self._appointment(
            day=self.today,
            hour=9,
            business=self.business_b,
            client=self.client_b,
            service=self.service_b,
        )

        response = self.client.post(
            reverse("agenda:appointment_confirmation", args=[other.pk]),
            {"confirmacion": Appointment.CONFIRMATION_CONFIRMED},
        )

        self.assertEqual(response.status_code, 404)
        other.refresh_from_db()
        self.assertEqual(other.confirmation_status, Appointment.CONFIRMATION_PENDING)

    def test_day_filters_by_confirmation_and_reminder(self):
        pending = self._appointment(day=self.today, hour=9)
        reminded = self._appointment(
            day=self.today,
            hour=11,
            reminded_at=timezone.now(),
        )
        confirmed = self._appointment(day=self.today, hour=13)
        confirmed.confirmation_status = Appointment.CONFIRMATION_CONFIRMED
        confirmed.save(update_fields=("confirmation_status", "updated_at"))

        by_confirmation = self.client.get(
            reverse("agenda:day"),
            {
                "fecha": self.today.isoformat(),
                "confirmacion": Appointment.CONFIRMATION_PENDING,
            },
        )
        by_reminder = self.client.get(
            reverse("agenda:day"),
            {"fecha": self.today.isoformat(), "recordatorio": "pending"},
        )

        self.assertEqual(
            list(by_confirmation.context["appointments"]),
            [pending, reminded],
        )
        self.assertEqual(list(by_reminder.context["appointments"]), [pending, confirmed])

    def test_whatsapp_confirmation_link_uses_client_phone(self):
        appointment = self._appointment(day=self.today, hour=9)

        self.assertIn(
            f"https://wa.me/{self.client_a.whatsapp_number}",
            appointment.whatsapp_confirmation_url,
        )
        self.assertIn("confirm", appointment.confirmation_text.lower())


class IncomePeriodTests(AgendaTestBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.user_a)

    def test_income_supports_day_week_and_month_views(self):
        appointment = self._appointment(
            day=self.today,
            hour=9,
            status=Appointment.STATUS_COMPLETED,
            price=Decimal("10000.00"),
        )

        for view, expected_kind in (("dia", "dia"), ("semana", "semana"), ("mes", "mes")):
            with self.subTest(view=view):
                response = self.client.get(
                    reverse("agenda:income"),
                    {"vista": view, "fecha": self.today.isoformat()},
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context["period_kind"], expected_kind)
                self.assertEqual(response.context["income_total"], Decimal("10000.00"))
                self.assertIn(appointment, response.context["completed_list"])

    def test_income_keeps_legacy_month_param_and_invalid_view(self):
        self._appointment(
            day=self.today,
            hour=9,
            status=Appointment.STATUS_COMPLETED,
            price=Decimal("10000.00"),
        )
        legacy = self.client.get(
            reverse("agenda:income"),
            {"mes": self.today.strftime("%Y-%m")},
        )
        invalid = self.client.get(reverse("agenda:income"), {"vista": "inventado"})

        self.assertEqual(legacy.context["period_kind"], "mes")
        self.assertEqual(invalid.context["period_kind"], "mes")
        self.assertEqual(invalid.status_code, 200)

    def test_income_compares_with_previous_day(self):
        self._appointment(
            day=self.today - timedelta(days=1),
            hour=9,
            status=Appointment.STATUS_COMPLETED,
            price=Decimal("6000.00"),
        )
        self._appointment(
            day=self.today,
            hour=9,
            status=Appointment.STATUS_COMPLETED,
            price=Decimal("12000.00"),
        )

        response = self.client.get(
            reverse("agenda:income"),
            {"vista": "dia", "fecha": self.today.isoformat()},
        )

        self.assertEqual(response.context["previous_income_total"], Decimal("6000.00"))
        self.assertEqual(response.context["income_change_percent"], 100.0)
        self.assertContains(response, "vs. día anterior")


class ScheduleCopyTests(AgendaTestBase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.user_a)

    def test_copy_monday_to_weekdays_without_duplicates(self):
        ScheduleBlock.objects.create(
            business=self.business_a,
            weekday=0,
            start_time=time(9, 0),
            end_time=time(13, 0),
        )
        ScheduleBlock.objects.create(
            business=self.business_a,
            weekday=0,
            start_time=time(15, 0),
            end_time=time(19, 0),
        )

        first = self.client.post(reverse("agenda:schedule_copy_monday"))
        second = self.client.post(reverse("agenda:schedule_copy_monday"))

        self.assertRedirects(first, reverse("agenda:schedule"))
        self.assertEqual(second.status_code, 302)
        self.assertEqual(
            self.business_a.schedule_blocks.filter(weekday__in=[1, 2, 3, 4]).count(),
            8,
        )

    def test_copy_monday_requires_monday_blocks(self):
        response = self.client.post(reverse("agenda:schedule_copy_monday"))

        self.assertRedirects(response, reverse("agenda:schedule"))
        self.assertFalse(self.business_a.schedule_blocks.exists())
