from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from agenda.availability import day_bounds
from agenda.models import Appointment


class Command(BaseCommand):
    help = (
        "Envía por email los recordatorios de los turnos programados y marca "
        "los enviados como recordados."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--days",
            type=int,
            default=1,
            help="Días de anticipación: 0 = hoy, 1 = mañana (por defecto).",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Lista los envíos sin enviar emails ni marcar los turnos.",
        )

    def handle(self, *args, **options):
        days = options["days"]
        if days < 0:
            raise CommandError("--days tiene que ser 0 o mayor.")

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

        sent = skipped = failed = 0
        for appointment in appointments:
            recipient = appointment.client.email.strip()
            if not recipient:
                skipped += 1
                continue

            if options["dry_run"]:
                self.stdout.write(f"[simulación] {recipient}: {appointment.reminder_text}")
                sent += 1
                continue

            try:
                send_mail(
                    subject=f"Recordatorio de turno en {appointment.business.name}",
                    message=appointment.reminder_text,
                    from_email=settings.DEFAULT_FROM_EMAIL,
                    recipient_list=[recipient],
                    fail_silently=False,
                )
            except Exception as exc:
                failed += 1
                self.stderr.write(f"No se pudo enviar a {recipient}: {exc}")
                continue

            # Si alguien marcó el recordatorio mientras se enviaba, no lo pisamos.
            updated = Appointment.objects.filter(
                pk=appointment.pk,
                reminded_at__isnull=True,
            ).update(reminded_at=timezone.now())
            if updated:
                sent += 1
            else:
                skipped += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Recordatorios: {sent} enviados, {skipped} omitidos, {failed} fallidos."
            )
        )
