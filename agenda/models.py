from decimal import Decimal
from urllib.parse import quote

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q, Sum
from django.utils import timezone

WEEKDAY_CHOICES = (
    (0, "Lunes"),
    (1, "Martes"),
    (2, "Miércoles"),
    (3, "Jueves"),
    (4, "Viernes"),
    (5, "Sábado"),
    (6, "Domingo"),
)


class ScheduleBlock(models.Model):
    business = models.ForeignKey(
        "businesses.Business",
        on_delete=models.CASCADE,
        related_name="schedule_blocks",
        verbose_name="negocio",
    )
    weekday = models.PositiveSmallIntegerField("día", choices=WEEKDAY_CHOICES)
    start_time = models.TimeField("desde")
    end_time = models.TimeField("hasta")
    created_at = models.DateTimeField("creado", auto_now_add=True)
    updated_at = models.DateTimeField("actualizado", auto_now=True)

    class Meta:
        ordering = ("weekday", "start_time")
        verbose_name = "bloque de horario"
        verbose_name_plural = "bloques de horario"
        constraints = [
            models.CheckConstraint(
                condition=Q(end_time__gt=F("start_time")),
                name="schedule_block_end_after_start",
            ),
            models.CheckConstraint(
                condition=Q(weekday__gte=0, weekday__lte=6),
                name="schedule_block_valid_weekday",
            ),
        ]

    def __str__(self):
        day = dict(WEEKDAY_CHOICES).get(self.weekday, "?")
        return f"{day} {self.start_time:%H:%M}–{self.end_time:%H:%M}"


class TimeOff(models.Model):
    business = models.ForeignKey(
        "businesses.Business",
        on_delete=models.CASCADE,
        related_name="time_off",
        verbose_name="negocio",
    )
    start_date = models.DateField("desde")
    end_date = models.DateField("hasta")
    reason = models.CharField("motivo", max_length=160, blank=True)
    created_at = models.DateTimeField("creado", auto_now_add=True)

    class Meta:
        ordering = ("-start_date", "-id")
        verbose_name = "día libre"
        verbose_name_plural = "días libres"
        constraints = [
            models.CheckConstraint(
                condition=Q(end_date__gte=F("start_date")),
                name="time_off_end_on_or_after_start",
            )
        ]

    def __str__(self):
        if self.start_date == self.end_date:
            return self.start_date.strftime("%d/%m/%Y")
        return f"{self.start_date:%d/%m/%Y}–{self.end_date:%d/%m/%Y}"

    @property
    def is_single_day(self) -> bool:
        return self.start_date == self.end_date


class Appointment(models.Model):
    STATUS_SCHEDULED = "scheduled"
    STATUS_COMPLETED = "completed"
    STATUS_CANCELLED = "cancelled"
    STATUS_NO_SHOW = "no_show"
    REMINDER_CHANNEL_MANUAL = "manual"
    REMINDER_CHANNEL_EMAIL = "email"
    REMINDER_CHANNEL_CHOICES = (
        (REMINDER_CHANNEL_MANUAL, "Manual"),
        (REMINDER_CHANNEL_EMAIL, "Email"),
    )
    CONFIRMATION_PENDING = "pending"
    CONFIRMATION_CONFIRMED = "confirmed"
    CONFIRMATION_NO_ANSWER = "no_answer"
    CONFIRMATION_CHOICES = (
        (CONFIRMATION_PENDING, "Sin confirmar"),
        (CONFIRMATION_CONFIRMED, "Confirmada"),
        (CONFIRMATION_NO_ANSWER, "Sin respuesta"),
    )
    STATUS_CHOICES = (
        (STATUS_SCHEDULED, "Programado"),
        (STATUS_COMPLETED, "Completado"),
        (STATUS_CANCELLED, "Cancelado"),
        (STATUS_NO_SHOW, "No asistió"),
    )
    PAYMENT_METHOD_CASH = "cash"
    PAYMENT_METHOD_TRANSFER = "transfer"
    PAYMENT_METHOD_OTHER = "other"
    PAYMENT_METHOD_CHOICES = (
        (PAYMENT_METHOD_CASH, "Efectivo"),
        (PAYMENT_METHOD_TRANSFER, "Transferencia"),
        (PAYMENT_METHOD_OTHER, "Otro"),
    )

    business = models.ForeignKey(
        "businesses.Business",
        on_delete=models.CASCADE,
        related_name="appointments",
        verbose_name="negocio",
    )
    client = models.ForeignKey(
        "clients.Client",
        on_delete=models.PROTECT,
        related_name="appointments",
        verbose_name="cliente",
    )
    service = models.ForeignKey(
        "businesses.Service",
        on_delete=models.PROTECT,
        related_name="appointments",
        verbose_name="servicio",
    )
    service_name = models.CharField("servicio (histórico)", max_length=120)
    duration_minutes = models.PositiveSmallIntegerField(
        "duración (minutos)",
        validators=[MinValueValidator(5), MaxValueValidator(600)],
    )
    price = models.DecimalField(
        "precio",
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(Decimal("0"))],
    )
    start_at = models.DateTimeField("inicio")
    end_at = models.DateTimeField("fin")
    status = models.CharField(
        "estado",
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_SCHEDULED,
        db_index=True,
    )
    notes = models.TextField("notas", blank=True)
    reminded_at = models.DateTimeField("recordatorio marcado", null=True, blank=True)
    reminder_channel = models.CharField(
        "canal del recordatorio",
        max_length=10,
        blank=True,
        choices=REMINDER_CHANNEL_CHOICES,
    )
    confirmation_status = models.CharField(
        "confirmación",
        max_length=12,
        choices=CONFIRMATION_CHOICES,
        default=CONFIRMATION_PENDING,
        db_index=True,
    )
    created_at = models.DateTimeField("creado", auto_now_add=True)
    updated_at = models.DateTimeField("actualizado", auto_now=True)

    class Meta:
        ordering = ("start_at", "id")
        verbose_name = "turno"
        verbose_name_plural = "turnos"
        indexes = [
            models.Index(
                fields=("business", "start_at"),
                name="appt_business_start_idx",
            ),
            models.Index(
                fields=("business", "status", "start_at"),
                name="appt_business_status_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(end_at__gt=F("start_at")),
                name="appointment_end_after_start",
            )
        ]
        # PostgreSQL also gets an EXCLUDE constraint for overlapping
        # appointments. It is added with raw SQL in migration 0003 because
        # SQLite (used for local development) does not support EXCLUDE.

    def __str__(self):
        if timezone.is_aware(self.start_at):
            local_start = timezone.localtime(self.start_at)
        else:
            local_start = self.start_at
        return f"{self.client.name} · {local_start:%d/%m/%Y %H:%M}"

    @property
    def price_display(self) -> str:
        if self.price is None:
            return "Sin precio"
        if self.price == self.price.to_integral():
            return "$" + f"{self.price:,.0f}".replace(",", ".")
        return "$" + f"{self.price:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

    @property
    def status_badge_class(self) -> str:
        return {
            self.STATUS_SCHEDULED: "badge-scheduled",
            self.STATUS_COMPLETED: "badge-completed",
            self.STATUS_CANCELLED: "badge-cancelled",
            self.STATUS_NO_SHOW: "badge-no-show",
        }.get(self.status, "badge-scheduled")

    @property
    def is_reminded(self) -> bool:
        return self.reminded_at is not None

    @property
    def paid_total(self) -> Decimal:
        if self.pk is None:
            return Decimal("0.00")
        if "payments" in getattr(self, "_prefetched_objects_cache", {}):
            return sum(
                (payment.amount for payment in self.payments.all() if not payment.is_void),
                Decimal("0.00"),
            )
        total = self.payments.filter(is_void=False).aggregate(total=Sum("amount"))["total"]
        return total or Decimal("0.00")

    @property
    def balance_due(self) -> Decimal:
        if self.price is None:
            return Decimal("0.00")
        return max(self.price - self.paid_total, Decimal("0.00"))

    @property
    def payment_methods_display(self) -> str:
        labels = []
        for payment in self.payments.all():
            if payment.is_void:
                continue
            label = payment.get_method_display()
            if label not in labels:
                labels.append(label)
        return ", ".join(labels)

    @property
    def payment_status_key(self) -> str:
        paid_total = self.paid_total
        if paid_total == 0:
            return "pending" if self.price is None else "unregistered"
        if self.price is not None and paid_total >= self.price:
            return "paid"
        return "deposit"

    @property
    def payment_status_label(self) -> str:
        return {
            "unregistered": "Sin registrar",
            "paid": "Pagado",
            "deposit": "Seña",
            "pending": "Pendiente",
        }[self.payment_status_key]

    @property
    def payment_badge_class(self) -> str:
        return {
            "unregistered": "badge-neutral",
            "paid": "badge-completed",
            "deposit": "badge-scheduled",
            "pending": "badge-no-show",
        }[self.payment_status_key]

    @property
    def last_payment_method(self) -> str:
        payment = self.payments.filter(is_void=False).first()
        return payment.method if payment else ""

    @property
    def confirmation_badge_class(self) -> str:
        return {
            self.CONFIRMATION_PENDING: "badge-no-show",
            self.CONFIRMATION_CONFIRMED: "badge-completed",
            self.CONFIRMATION_NO_ANSWER: "badge-cancelled",
        }.get(self.confirmation_status, "badge-neutral")

    @property
    def confirmation_text(self) -> str:
        if timezone.is_naive(self.start_at):
            local_start = timezone.make_aware(self.start_at)
        else:
            local_start = timezone.localtime(self.start_at)
        text = (
            f"Hola {self.client.name}, ¿confirmás tu turno de {self.service_name} "
            f"en {self.business.name} el {local_start:%d/%m/%Y} a las {local_start:%H:%M}?"
        )
        if self.business.whatsapp:
            text += " Respondeme por acá."
        return text

    @property
    def whatsapp_confirmation_url(self) -> str:
        number = self.client.whatsapp_number
        if not number:
            return ""
        return f"https://wa.me/{number}?text={quote(self.confirmation_text)}"

    @property
    def reminder_email_subject(self) -> str:
        return f"Recordatorio de turno en {self.business.name}"

    @property
    def reminder_channel_label(self) -> str:
        return dict(self.REMINDER_CHANNEL_CHOICES).get(self.reminder_channel, "")

    @property
    def reminder_text(self) -> str:
        if timezone.is_naive(self.start_at):
            local_start = timezone.make_aware(self.start_at)
        else:
            local_start = timezone.localtime(self.start_at)
        text = (
            f"Hola {self.client.name}, te recuerdo tu turno de "
            f"{self.service_name} en {self.business.name} el "
            f"{local_start:%d/%m/%Y} a las {local_start:%H:%M}. ¡Te espero!"
        )
        if self.business.whatsapp:
            text += f" Cualquier consulta, escribime al {self.business.whatsapp}."
        return text

    @property
    def whatsapp_reminder_url(self) -> str:
        number = self.client.whatsapp_number
        if not number:
            return ""
        return f"https://wa.me/{number}?text={quote(self.reminder_text)}"


class Payment(models.Model):
    KIND_DEPOSIT = "deposit"
    KIND_BALANCE = "balance"
    KIND_PAYMENT = "payment"
    KIND_CHOICES = (
        (KIND_DEPOSIT, "Seña"),
        (KIND_BALANCE, "Saldo"),
        (KIND_PAYMENT, "Pago"),
    )

    appointment = models.ForeignKey(
        Appointment,
        on_delete=models.CASCADE,
        related_name="payments",
        verbose_name="turno",
    )
    amount = models.DecimalField(
        "monto",
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    method = models.CharField(
        "medio de pago",
        max_length=20,
        choices=Appointment.PAYMENT_METHOD_CHOICES,
    )
    kind = models.CharField("tipo", max_length=20, choices=KIND_CHOICES)
    note = models.CharField("nota", max_length=200, blank=True)
    created_at = models.DateTimeField("registrado", auto_now_add=True)
    is_void = models.BooleanField("anulado", default=False)
    voided_at = models.DateTimeField("anulado el", null=True, blank=True)
    voided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="voided_payments",
        verbose_name="anulado por",
    )
    void_reason = models.CharField("motivo de anulación", max_length=200, blank=True)

    class Meta:
        ordering = ("-created_at", "-id")
        verbose_name = "cobro"
        verbose_name_plural = "cobros"
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="payment_amount_positive",
            )
        ]

    def __str__(self):
        return f"{self.get_kind_display()} · {self.amount} · {self.appointment_id}"

    @property
    def voided_by_email(self) -> str:
        return self.voided_by.email if self.voided_by_id else ""

    def void(self, *, user, reason: str):
        """Anula el cobro conservando el registro y quién lo anuló."""
        if self.is_void:
            raise ValueError("Este cobro ya está anulado.")
        self.is_void = True
        self.voided_at = timezone.now()
        self.voided_by = user
        self.void_reason = reason.strip()
        self.save(
            update_fields=(
                "is_void",
                "voided_at",
                "voided_by",
                "void_reason",
            )
        )
        return self

    @classmethod
    def record(cls, appointment, amount, method, note=""):
        paid_before = appointment.paid_total
        if paid_before > 0:
            kind = cls.KIND_BALANCE
        elif appointment.price is not None and amount >= appointment.price:
            kind = cls.KIND_PAYMENT
        else:
            kind = cls.KIND_DEPOSIT
        return cls.objects.create(
            appointment=appointment,
            amount=amount,
            method=method,
            kind=kind,
            note=note,
        )
