from datetime import timedelta
from decimal import Decimal

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone

OLD_STATE = [("agenda", "0005_appointment_amount_paid_appointment_payment_method_and_more")]
NEW_STATE = [("agenda", "0006_payment_records")]


class PaymentMigrationTests(TransactionTestCase):
    """La migration 0006 tiene que conservar los cobros que ya estaban cargados."""

    def setUp(self):
        executor = MigrationExecutor(connection)
        self.full_state = executor.loader.graph.leaf_nodes()
        # El resto de las apps quedan en su versión final; solo agenda vuelve atrás.
        other_apps = [node for node in self.full_state if node[0] != "agenda"]
        self.old_targets = other_apps + OLD_STATE
        self.new_targets = other_apps + NEW_STATE
        executor.migrate(self.old_targets)

        apps = executor.loader.project_state(self.old_targets).apps
        User = apps.get_model("accounts", "User")
        Specialty = apps.get_model("catalog", "Specialty")
        Business = apps.get_model("businesses", "Business")
        Service = apps.get_model("businesses", "Service")
        Client = apps.get_model("clients", "Client")
        Appointment = apps.get_model("agenda", "Appointment")

        user = User.objects.create(email="migracion@example.com", password="clave-de-prueba")
        specialty = Specialty.objects.get(slug="unas")
        business = Business.objects.create(
            owner=user,
            name="Negocio viejo",
            whatsapp="",
        )
        service = Service.objects.create(
            business=business,
            specialty=specialty,
            name="Servicio",
            duration_minutes=60,
            price=Decimal("10000.00"),
        )
        client = Client.objects.create(business=business, name="Clienta")

        def crear_turno(amount_paid, payment_method):
            start_at = timezone.now()
            return Appointment.objects.create(
                business=business,
                client=client,
                service=service,
                service_name=service.name,
                duration_minutes=service.duration_minutes,
                price=service.price,
                start_at=start_at,
                end_at=start_at + timedelta(minutes=60),
                status="completed",
                amount_paid=amount_paid,
                payment_method=payment_method,
            )

        crear_turno(Decimal("6000.00"), "cash")
        crear_turno(Decimal("10000.00"), "transfer")
        crear_turno(None, "")
        crear_turno(Decimal("0.00"), "cash")

        executor = MigrationExecutor(connection)
        executor.migrate(self.new_targets)
        self.new_apps = executor.loader.project_state(self.new_targets).apps

    def tearDown(self):
        MigrationExecutor(connection).migrate(self.full_state)

    def test_copia_los_cobros_viejos_como_pagos(self):
        Payment = self.new_apps.get_model("agenda", "Payment")

        pagos = list(Payment.objects.order_by("amount"))
        self.assertEqual(len(pagos), 2)

        seña = next(pago for pago in pagos if pago.amount == Decimal("6000.00"))
        self.assertEqual(seña.kind, "deposit")
        self.assertEqual(seña.method, "cash")
        self.assertEqual(seña.note, "Cobro migrado del registro anterior.")

        total = next(pago for pago in pagos if pago.amount == Decimal("10000.00"))
        self.assertEqual(total.kind, "payment")
        self.assertEqual(total.method, "transfer")
