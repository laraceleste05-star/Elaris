from dataclasses import dataclass, field
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from .availability import day_bounds
from .models import Appointment


@dataclass
class ReminderResult:
    sent: int = 0
    skipped: int = 0
    failed: int = 0
    messages: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def summary(self) -> str:
        return (
            f"Recordatorios: {self.sent} enviados, {self.skipped} omitidos, {self.failed} fallidos."
        )


def deliver_reminder(appointment) -> bool:
    """Envía un recordatorio y marca el turno solo si el email salió bien."""
    send_mail(
        subject=appointment.reminder_email_subject,
        message=appointment.reminder_text,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[appointment.client.email.strip()],
        fail_silently=False,
    )
    # UPDATE condicional: no pisamos una marca manual hecha durante el envío.
    return bool(
        Appointment.objects.filter(
            pk=appointment.pk,
            reminded_at__isnull=True,
        ).update(
            reminded_at=timezone.now(),
            reminder_channel=Appointment.REMINDER_CHANNEL_EMAIL,
            updated_at=timezone.now(),
        )
    )


def send_reminders(*, days: int = 1, dry_run: bool = False) -> ReminderResult:
    if days < 0:
        raise ValueError("days tiene que ser 0 o mayor.")

    result = ReminderResult()
    target_day = timezone.localdate() + timedelta(days=days)
    start_at, end_at = day_bounds(target_day)
    appointments = (
        Appointment.objects.filter(
            status=Appointment.STATUS_SCHEDULED,
            start_at__gte=start_at,
            start_at__lt=end_at,
            reminded_at__isnull=True,
        )
        .exclude(client__email="")
        .select_related("client", "business")
        .order_by("start_at", "id")
    )

    for appointment in appointments:
        recipient = appointment.client.email.strip()
        if not recipient:
            result.skipped += 1
            continue

        if dry_run:
            result.messages.append(f"[simulación] {recipient}: {appointment.reminder_text}")
            result.sent += 1
            continue

        try:
            sent = deliver_reminder(appointment)
        except Exception as exc:
            result.failed += 1
            result.errors.append(f"No se pudo enviar a {recipient}: {exc}")
            continue

        if sent:
            result.sent += 1
        else:
            result.skipped += 1

    return result
