import secrets

from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET

from agenda.reminders import send_reminders


def landing(request):
    if request.user.is_authenticated:
        return redirect("businesses:dashboard")
    return render(request, "core/landing.html")


def health(request):
    return JsonResponse({"status": "ok"})


def service_worker(request):
    content = (settings.BASE_DIR / "static" / "js" / "sw.js").read_text(encoding="utf-8")
    response = HttpResponse(content, content_type="application/javascript; charset=utf-8")
    response["Service-Worker-Allowed"] = "/"
    response["Cache-Control"] = "no-cache"
    return response


@require_GET
def cron_reminders(request):
    """Endpoint para Vercel Cron: envía los recordatorios de mañana."""
    expected = settings.CRON_SECRET
    if not expected:
        return JsonResponse({"error": "CRON_SECRET no configurado"}, status=503)

    authorization = request.headers.get("Authorization", "")
    if not secrets.compare_digest(authorization, f"Bearer {expected}"):
        return JsonResponse({"error": "No autorizado"}, status=401)

    try:
        result = send_reminders(days=1)
    except Exception:
        return JsonResponse(
            {"error": "No se pudieron procesar los recordatorios."},
            status=500,
        )

    return JsonResponse(
        {
            "ok": True,
            "sent": result.sent,
            "skipped": result.skipped,
            "failed": result.failed,
        }
    )
