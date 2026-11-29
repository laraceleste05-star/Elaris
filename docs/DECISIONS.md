# Decisiones de Elaris

## Producto

- Elaris es una app interna para profesionales de la belleza. No hay cuentas de clientes, reserva online, links de cancelación/reprogramación, páginas públicas ni personalización visual por negocio.
- Elaris es la única marca. El nombre del negocio es una etiqueta interna y no altera tema, URL ni identidad visual.
- Una cuenta equivale a una profesional y a un negocio en el MVP. No hay equipo ni múltiples negocios por cuenta.
- Los rubros iniciales son fijos: Uñas, Pestañas y Cejas. No se incluye “Otro” por ahora.
- El catálogo inicial se siembra con servicios y duraciones estimadas. Los precios quedan vacíos para completarlos después.
- El onboarding crea el negocio, asocia los rubros elegidos y copia los servicios seleccionados. Archivar un servicio no borra historial.
- Los clientes y los servicios se archivan y se reactivan; no se eliminan desde el panel.

## Cuenta y acceso

- Registro e inicio de sesión con email y contraseña. En el MVP no hay verificación de email ni login con Google.
- La recuperación de contraseña usa las vistas de Django y un link por email de un solo uso, válido 24 horas por defecto (`DJANGO_PASSWORD_RESET_TIMEOUT`).
- El pedido de recuperación no revela si el email existe: siempre muestra la misma pantalla y solo envía el correo cuando la cuenta está activa.
- En producción el envío requiere SMTP configurado. Si no, el check `elaris.W001` avisa y el link queda en los logs en lugar de llegar por email.
- No hay 2FA ni preguntas de seguridad en el MVP.

## Stack

- Django 5.2 LTS + templates server-side + HTMX + Tailwind CSS 4.
- PostgreSQL en producción. SQLite queda como fallback explícito para desarrollo local cuando no hay `DATABASE_URL`.
- El deploy de producción usa Vercel (preset Django) y Neon como PostgreSQL del Marketplace. Vercel tiene filesystem de solo lectura, así que SQLite no se usa en producción.
- Sin SPA ni API REST para el MVP.
- Autenticación por email y contraseña con modelo de usuario propio (`accounts.User`).
- Tailwind se compila con la CLI y se sirve como archivo estático; no se usa CDN para el CSS de la app.
- Gunicorn + WhiteNoise para servir la app fuera de Vercel; en Vercel la app corre como función serverless con `collectstatic` en el build.

## Configuración y calidad

- `DEBUG` por defecto es `False`. La suite de tests lo habilita automáticamente (`IS_TESTING = "test" in sys.argv`); en desarrollo local se usa `DJANGO_DEBUG=1` desde `.env`.
- Con `DEBUG=0` la app frena en el arranque si faltan `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS` o `DATABASE_URL`, o si `ALLOWED_HOSTS` incluye `*`. Mejor fallar temprano que responder 400/403 o escribir en SQLite en producción.
- `SECURE_PROXY_SSL_HEADER` solo se activa fuera de desarrollo: detrás de Vercel/Nginx el esquema real viene en `X-Forwarded-Proto`.
- Las dependencias de producción viven solo en `requirements.txt`; `pyproject.toml` conserva la configuración de ruff para no duplicar versiones.
- GitHub Actions corre en cada push a `main` y en cada PR: tests, `ruff check`, `ruff format --check`, `makemigrations --check --dry-run` y `check --deploy --fail-level WARNING` con un entorno de producción simulado.
- Los tests de migración usan `TransactionTestCase` y `MigrationExecutor` para verificar que la copia de cobros viejos a `Payment` funciona con datos reales.

## Datos y aislamiento

- Una sola base y un solo esquema con `business_id` como límite de pertenencia. No se usa schema-per-tenant.
- Las consultas de negocio se filtran siempre por la profesional autenticada. Las vistas de edición usan `get_object_or_404(..., business=business)` para impedir acceso cruzado.
- Se agregan tests de aislamiento entre dos negocios.
- `User` 1:1 `Business`; `Business` M2M `Specialty`; `Business` 1:N `Service`; `Business` 1:N `Client`; `Business` 1:N `Appointment`, `ScheduleBlock` y `TimeOff`.
- `Business` guarda un `whatsapp` opcional que se agrega al final de los recordatorios.
- `Appointment` guarda snapshot de `service_name`, `duration_minutes` y `price`. Así el historial no cambia si después se edita el servicio.
- `Appointment` guarda `reminded_at` para recordatorios. Los cobros están en `Payment` (1:N), con monto, medio, tipo y nota.
- En PostgreSQL, la migración `agenda.0003_exclude_overlapping_appointments` agrega `btree_gist` y una restricción `EXCLUDE` sobre `business_id` y `tstzrange(start_at, end_at, '[)')`, excluyendo turnos cancelados. SQLite no soporta esa restricción: en desarrollo la validación de superposición es de aplicación.

## Catálogo inicial

- Uñas: Belleza de manos, Semi permanente, Capping, Soft gel, Esculpidas en gel, Esculpidas en acrílico, Esculpidas en polygel, Esmaltado semi en pies, Service (mantenimiento/retiro).
- Pestañas: Lifting, Clásicas, Efecto rímel, Volumen brasilero, Volumen 3D, Volumen 4D, Volumen 5D, Foxy, Efecto coreano.
- Cejas: Perfilado, Laminado, Henna.
- “Service” se interpreta como mantenimiento/retiro y dura 60 minutos.
- Las duraciones son estimadas y editables.

## Servicios

- Cada servicio pertenece a uno de los rubros elegidos por el negocio.
- El nombre es único por negocio y rubro, sin distinguir mayúsculas.
- La duración se valida entre 5 y 600 minutos.
- El precio es opcional; los precios se muestran en pesos argentinos.
- Archivar un servicio lo saca de la oferta de turnos nuevos sin borrar turnos anteriores.

## Clientes

- La ficha guarda nombre, teléfono/WhatsApp, email y notas privadas.
- La búsqueda es por nombre, teléfono o email.
- El listado se pagina de a 20.
- Un cliente archivado no se ofrece para turnos nuevos, pero su ficha y su historial siguen disponibles.
- No hay datos de clientes compartidos entre negocios.

## Horarios y disponibilidad

- `ScheduleBlock` representa un bloque de atención dentro de un día de la semana.
- Se permiten varios bloques por día; los huecos entre bloques son descansos.
- `TimeOff` es un rango de días libres con motivo opcional.
- Los turnos se validan contra bloques, días libres y otros turnos no cancelados.
- La disponibilidad se calcula en intervalos de 15 minutos, con la duración del servicio elegido.
- El horario sugerido crea lunes a viernes de 9 a 13 y de 15 a 19, y sábado de 9 a 13. Es solo un punto de partida editable.
- La agenda diaria muestra la disponibilidad del servicio elegido. El selector usa HTMX para actualizar el panel sin recargar.
- La agenda diaria se renderiza como una línea de tiempo de tarjetas. Cada acción (estado, recordatorio, cobro y anulación) es un form con `hx-post` que reemplaza solo su tarjeta; sin HTMX, el mismo form funciona con redirect y mensajes.
- `_redirect_after_appointment` devuelve el partial de la tarjeta cuando la request trae `HX-Request`. Los mensajes de Django se muestran dentro de la tarjeta mediante `partials/mini_messages.html`.
- Las confirmaciones destructivas usan `hx-confirm`; el JS las respeta como fallback cuando HTMX no está cargado y usa delegación para cubrir contenido inyectado.

## Turnos

- Un turno tiene un cliente y un servicio.
- Al guardar se calcula `end_at` a partir de `start_at` y la duración.
- Se guarda un snapshot de nombre, duración y precio del servicio.
- Si el precio se deja vacío, se copia el precio actual del servicio. Si se ingresa `0`, se respeta como turno sin cargo.
- Estados: `scheduled`, `completed`, `cancelled`, `no_show`.
- Las transiciones permitidas son:
  - programado → completado, cancelado o no asistió;
  - cancelado o no asistió → programado (reabrir), siempre que el horario siga disponible.
- Los turnos se muestran en la agenda semanal, la agenda diaria, la ficha de cliente, el panel y el detalle del turno.
- La agenda semanal no cuenta turnos cancelados; el detalle diario sí los muestra para conservar contexto.
- La ficha de cliente resume facturación, cobros vigentes, servicio más frecuente entre turnos completados y últimos pagos (con auditoría de anulación). El link “Nuevo turno” precarga cliente, fecha y servicio activo más frecuente; si el servicio frecuente está archivado, se omite el parámetro.

## Cobros

- Un turno puede tener varios `Payment`, cada uno con monto, medio, tipo (`seña`, `saldo` o `pago`) y nota opcional.
- Los medios de pago son efectivo, transferencia y otro.
- Los estados de cobro se derivan del total cobrado:
  - sin pagos y con precio: “Sin registrar”;
  - sin pagos y sin precio: “Pendiente”;
  - total mayor a cero y menor al precio: “Seña”;
  - total mayor o igual al precio: “Pagado”.
- Monto y medio son obligatorios al registrar un cobro; la nota es opcional.
- `PaymentForm` precarga el saldo pendiente y el último medio no anulado del turno. En la agenda diaria ese form se usa dentro de cada tarjeta (“Cobro rápido”) y sus errores vuelven en la misma tarjeta vía mensajes de Django.
- El monto no puede superar el saldo pendiente del turno cuando el turno tiene precio. Se valida dentro de una transacción con el turno bloqueado para evitar cobros simultáneos duplicados.
- Se puede registrar la seña antes del turno y el saldo después; cada cobro queda guardado y se conserva al cambiar de estado.
- Para corregir un cobro cargado por error se anula, no se borra: `Payment` guarda `is_void`, `voided_at`, `voided_by` y `void_reason`. El motivo es obligatorio.
- Los cobros anulados siguen en el historial, pero no suman al total cobrado, a los medios de pago ni a los exports; liberan saldo para cargar el importe correcto.
- El cobro no modifica el ingreso facturado: son dos lecturas distintas del mismo turno.

## Confirmación de asistencia

- `confirmation_status` arranca en `pending` y puede pasar a `confirmed` o `no_answer`.
- La confirmación es una herramienta de la profesional, no un link público: se marca desde la tarjeta del día o desde el detalle del turno.
- El mensaje de confirmación se arma con los mismos datos del turno y usa `wa.me` cuando la clienta tiene teléfono; Elaris no envía el mensaje por ella.
- Los filtros de confirmación y recordatorio viven en la querystring para poder compartir o volver al mismo estado.

## Ingresos

- El resumen de ingresos puede trabajar por día, semana (lunes a domingo) o mes calendario.
- El parámetro `mes` sigue aceptado por links guardados; la UI nueva usa `vista` y `fecha`.
- Los totales del período y del período anterior salen del mismo helper (`agenda.stats`), para que “facturado”, “cobrado” y “pendiente” signifiquen lo mismo en panel, ingresos y cierre de caja.
- La comparación con el período anterior se calcula sobre lo facturado; si el período anterior fue cero, no se muestra un porcentaje engañoso.
- Los bloques de horario y los días libres se consultan una sola vez por rango en vez de una consulta por día.
- Solo se suman turnos con estado completado.
- Un turno completado sin precio no suma al total ni al ticket promedio.
- El detalle incluye cantidad de turnos completados, ticket promedio, cancelados, ausencias y agrupación por rubro y servicio.
- El resumen muestra por separado lo facturado, lo cobrado y lo pendiente de cobro.
- Lo cobrado se suma de los `Payment` de los turnos completados; lo pendiente es la diferencia contra el precio.
- Lo cobrado en un turno completado sin precio se cuenta como cobrado, pero no altera el ingreso facturado.
- No hay liquidación de comisiones ni impuestos en el MVP.

## Cierre de caja y uso diario

- `DailyClosure` guarda un snapshot por negocio y día; el par `business` + `day` es único.
- Los totales se recalculan siempre en el servidor al guardar: el formulario solo permite cargar diferencia de efectivo y notas. Así no se puede maquear el resumen desde el POST.
- Guardar el mismo día actualiza el cierre existente, no crea otro.
- La diferencia de efectivo es positiva si sobró y negativa si faltó; el valor se muestra con etiqueta “Sobró / Faltó / Cuadró”.
- El centro “Qué hacer hoy” del panel muestra cuatro colas accionables: confirmar, recordar, cobrar y recontactar. Cada contador abre la vista correspondiente ya filtrada.
- “Recontactar” usa la misma regla que la lista de clientes: sin turnos futuros y con última visita completada de más de 30 días.
- La guía de uso es una página interna, no un PDF: se actualiza con el código y enlaza las pantallas reales.
- En móvil se priorizan cuatro accesos grandes; el menú completo sigue disponible en “Menú”. Los avisos son toasts con cierre automático.

## Optimización y mantenimiento

- `agenda/stats.py` centraliza los cálculos compartidos y evita consultas N+1 al precargar turnos, pagos, bloques y días libres.
- Los helpers de período (`resolve_period`, `period_bounds`) son la única fuente de límites de fecha; las vistas no arman rangos a mano.
- Se prefieren comentarios cortos que explican por qué se hace algo (auditoría, unicidad, fail-closed) sobre comentarios que repiten el código.
- Vercel instala dependencias desde `[project].dependencies` de `pyproject.toml`, no desde `requirements.txt`. Ambos archivos se mantienen iguales y un test lo verifica para evitar que el deploy rompa sin aviso.

## Recordatorios

- El recordatorio manual sigue disponible y no depende del SMTP: se prepara desde `/panel/recordatorios/` o desde el detalle del turno.
- El recordatorio automático es un management command (`send_appointment_reminders`) y un endpoint HTTP para Vercel Cron; no hay un worker dentro del proceso web. Ambos usan `agenda.reminders.send_reminders`, con la configuración de producción de la propia app.
- `vercel.json` registra `GET /internal/cron/recordatorios` a las `09:00 UTC`. El endpoint compara `Authorization: Bearer <CRON_SECRET>` con la variable de entorno del proyecto de Vercel usando `compare_digest`; sin secreto responde `503` y con secreto inválido `401`. El valor vive solo en Vercel, no en GitHub.
- La operación es idempotente porque los turnos con `reminded_at` quedan fuera de la consulta: un reintento de Vercel o una ejecución manual posterior no duplica emails.
- Por defecto se envían los turnos de mañana; `--days 0` permite los de hoy y `--days N` los de N días adelante. `--dry-run` lista los destinos sin enviar ni marcar.
- Solo se envía a turnos programados con email de cliente y sin `reminded_at`. El cuerpo es `reminder_text`, el mismo texto del recordatorio manual.
- Se marca `reminded_at` solo después de un envío exitoso, con un `UPDATE` condicional para no pisar una marca manual hecha mientras se enviaba. Si falla el SMTP, el turno queda pendiente y el error se informa en stderr.
- `reminder_channel` distingue `manual` de `email`. La marca manual y el reenvío comparten `agenda.reminders.deliver_reminder`; desmarcar limpia ambos campos, y editar un turno que cambia el texto también los limpia porque el recordatorio anterior deja de ser válido.
- La página de recordatorios muestra asunto, destinatario y cuerpo del email, además del canal y la fecha en que se marcó.
- Se prepara desde `/panel/recordatorios/` o desde el detalle del turno.
- La página muestra por defecto los turnos de mañana y permite navegar por fecha.
- Solo lista turnos programados; los recordados siguen visibles para poder desmarcarlos.
- Elaris arma un texto con el nombre del cliente, servicio, negocio, fecha y hora.
- Si el negocio tiene WhatsApp cargado, se agrega al final del mensaje.
- El botón “Abrir WhatsApp” usa `wa.me` con el teléfono del cliente normalizado. Si no hay teléfono, solo se puede copiar el mensaje.
- “Marcar recordado” guarda `reminded_at`; se puede desmarcar.
- El panel avisa cuántos turnos de mañana están agendados y cuántos siguen sin recordar.
- No se integra la API de WhatsApp en el MVP: no hay envío automático.

## Branding

- Los assets se derivan del PNG provisto en `design/logo-elaris-source.png` con `scripts/build_brand_assets.py`.
- Paleta base: crema `#FAF5EC`, azul grisáceo `#5D7084`, celeste `#8BBFDE`.
- Se usa logo horizontal en landing/login, isotipo en ícono y marca de agua del panel, y favicon derivado del isotipo.
- La bajada “turnos de belleza” se usa en la landing; el panel prioriza el logo horizontal sin bajada.

## Fuera del MVP

- Cuentas de clientes o login de clientes.
- Reserva online, links de cancelación/reprogramación y páginas públicas.
- Branding por negocio, logo propio, galería o temas personalizados.
- Mercado Pago, cobros online, suscripciones, planes y límites.
- Equipo, múltiples profesionales por negocio o múltiples negocios por cuenta.
- Reseñas, promociones, fidelidad y analítica avanzada.
- Integración con la API de WhatsApp.
- Directorio público de profesionales.
