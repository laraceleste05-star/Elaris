"""Cálculos de agenda e ingresos compartidos por panel, ingresos y cierre de caja.

La idea de este módulo es que un mismo número signifique lo mismo en toda la
app: "facturado" es precio de turnos completados, "cobrado" son pagos vigentes
y "pendiente" es la diferencia contra el precio de cada turno.
"""

from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.utils.dateparse import parse_date

from .availability import day_bounds
from .models import Appointment

PERIOD_DAY = "dia"
PERIOD_WEEK = "semana"
PERIOD_MONTH = "mes"
PERIOD_CHOICES = (PERIOD_DAY, PERIOD_WEEK, PERIOD_MONTH)


def parse_date_or_none(value):
    """Parsea fechas de la URL; valores raros vuelven None para usar un default."""
    if not value:
        return None
    try:
        return parse_date(value)
    except (TypeError, ValueError):
        return None


def parse_month_or_none(value):
    """Acepta `YYYY-MM` y también `YYYY-MM-DD` para no romper links viejos."""
    if not value:
        return None
    try:
        year, month = (int(part) for part in value.split("-", 1)[:2])
        return date(year, month, 1)
    except (TypeError, ValueError):
        return None


def _add_days(day, amount):
    return day + timedelta(days=amount)


def _add_month(day, amount):
    total = day.year * 12 + day.month - 1 + amount
    year, month = divmod(total, 12)
    return date(year, month + 1, 1)


def period_bounds(kind, selected_day):
    """Devuelve inicio, fin (exclusivo), período anterior y etiquetas.

    El fin siempre es exclusivo para poder usarlo directamente en `start_at__lt`.
    La semana arranca el lunes, como la agenda de la app.
    """
    if kind == PERIOD_DAY:
        start = selected_day
        end = _add_days(start, 1)
        previous_start = _add_days(start, -1)
        previous_end = start
        unit = "día"
    elif kind == PERIOD_WEEK:
        start = selected_day - timedelta(days=selected_day.weekday())
        end = _add_days(start, 7)
        previous_start = _add_days(start, -7)
        previous_end = start
        unit = "semana"
    else:
        kind = PERIOD_MONTH
        start = selected_day.replace(day=1)
        end = _add_month(start, 1)
        previous_start = _add_month(start, -1)
        previous_end = start
        unit = "mes"

    label = {
        PERIOD_DAY: start.strftime("%d/%m/%Y"),
        PERIOD_WEEK: f"{start:%d/%m} – {_add_days(end, -1):%d/%m/%Y}",
        PERIOD_MONTH: start.strftime("%B %Y").capitalize(),
    }[kind]

    return {
        "kind": kind,
        "unit": unit,
        "start": start,
        "end": end,
        "previous_start": previous_start,
        "previous_end": previous_end,
        "label": label,
    }


def resolve_period(request, today):
    """Lee `vista`, `fecha` y el legacy `mes` de la querystring."""
    kind = request.GET.get("vista", PERIOD_MONTH)
    if kind not in PERIOD_CHOICES:
        kind = PERIOD_MONTH

    selected = parse_date_or_none(request.GET.get("fecha"))
    if selected is None and kind == PERIOD_MONTH:
        selected = parse_month_or_none(request.GET.get("mes"))
    selected = selected or today

    return period_bounds(kind, selected)


def appointment_period_stats(business, start_day, end_day):
    """Resume un rango de fechas con una sola consulta de turnos.

    Los pagos se precargan para que `paid_total` y `balance_due` no consulten
    la base una vez por turno. Los cobros anulados se ignoran en `collected`.
    """
    start_at, _ = day_bounds(start_day)
    end_at, _ = day_bounds(end_day)
    appointments = list(
        business.appointments.filter(start_at__gte=start_at, start_at__lt=end_at)
        .select_related("client", "service", "service__specialty")
        .prefetch_related("payments")
        .order_by("start_at", "id")
    )

    completed = [item for item in appointments if item.status == Appointment.STATUS_COMPLETED]
    billed_total = sum(
        (item.price for item in completed if item.price is not None), Decimal("0.00")
    )
    collected_total = sum(
        (
            payment.amount
            for item in completed
            for payment in item.payments.all()
            if not payment.is_void
        ),
        Decimal("0.00"),
    )
    pending_total = sum(
        (item.balance_due for item in completed if item.price is not None),
        Decimal("0.00"),
    )

    return {
        "appointments": appointments,
        "completed": completed,
        "billed_total": billed_total,
        "collected_total": collected_total,
        "pending_total": pending_total,
        "completed_count": len(completed),
        "scheduled_count": sum(
            1 for item in appointments if item.status == Appointment.STATUS_SCHEDULED
        ),
        "cancelled_count": sum(
            1 for item in appointments if item.status == Appointment.STATUS_CANCELLED
        ),
        "no_show_count": sum(
            1 for item in appointments if item.status == Appointment.STATUS_NO_SHOW
        ),
        "missing_price_count": sum(1 for item in completed if item.price is None),
    }


def group_by_service(completed):
    """Agrupa turnos completados por nombre histórico de servicio."""
    groups = {}
    for appointment in completed:
        row = groups.setdefault(
            appointment.service_name,
            {"service_name": appointment.service_name, "total": Decimal("0.00"), "count": 0},
        )
        row["count"] += 1
        if appointment.price is not None:
            row["total"] += appointment.price
    return sorted(groups.values(), key=lambda row: (-row["total"], row["service_name"]))


def group_by_specialty(completed):
    """Agrupa por rubro; los turnos sin rubro se muestran como 'Sin rubro'."""
    groups = {}
    for appointment in completed:
        specialty = getattr(appointment.service, "specialty", None)
        name = specialty.name if specialty else "Sin rubro"
        row = groups.setdefault(
            name, {"specialty_name": name, "total": Decimal("0.00"), "count": 0}
        )
        row["count"] += 1
        if appointment.price is not None:
            row["total"] += appointment.price
    return sorted(groups.values(), key=lambda row: (-row["total"], row["specialty_name"]))


def available_minutes(business, start_day, end_day, appointments):
    """Minutos disponibles del rango, descontando días libres.

    Los bloques y días libres se consultan una sola vez; antes se consultaban
    por día, lo que hacía crecer el costo con la cantidad de días del período.
    """
    blocks_by_weekday = defaultdict(list)
    for block in business.schedule_blocks.all():
        blocks_by_weekday[block.weekday].append(block)

    last_day = _add_days(end_day, -1)
    time_off_ranges = list(
        business.time_off.filter(start_date__lte=last_day, end_date__gte=start_day)
    )

    total = 0
    current = start_day
    while current < end_day:
        is_day_off = any(item.start_date <= current <= item.end_date for item in time_off_ranges)
        if not is_day_off:
            for block in blocks_by_weekday[current.weekday()]:
                minutes = int(
                    (
                        datetime.combine(current, block.end_time)
                        - datetime.combine(current, block.start_time)
                    ).total_seconds()
                    // 60
                )
                total += minutes
        current = _add_days(current, 1)

    booked = sum(
        item.duration_minutes
        for item in appointments
        if item.status != Appointment.STATUS_CANCELLED
    )
    occupancy = round((booked / total) * 100, 1) if total else None
    return total, booked, occupancy
