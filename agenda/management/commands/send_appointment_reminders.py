from django.core.management.base import BaseCommand, CommandError

from agenda.reminders import send_reminders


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
        try:
            result = send_reminders(
                days=options["days"],
                dry_run=options["dry_run"],
            )
        except ValueError as error:
            raise CommandError(str(error)) from error

        for message in result.messages:
            self.stdout.write(message)
        for error in result.errors:
            self.stderr.write(error)
        self.stdout.write(self.style.SUCCESS(result.summary))
