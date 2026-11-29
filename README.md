# Elaris

Elaris es el espacio de gestión para profesionales de la belleza. La marca es siempre Elaris: cada profesional crea su cuenta, usa el nombre de su negocio como etiqueta interna y elige sus rubros y servicios. No hay página pública ni personalización visual por negocio.

## Estado actual

El MVP está implementado de punta a punta: cuenta, onboarding, servicios, clientes, horarios, agenda de turnos, estados, confirmación de asistencia, disponibilidad, recordatorios manuales y automáticos por email, cobros con anulación auditada, ingresos por día/semana/mes, cierre de caja, guía de uso y navegación móvil. La app funciona con SQLite para desarrollo local y con PostgreSQL en producción. En Vercel se usa Neon como base PostgreSQL porque el sistema de archivos serverless es de solo lectura.

## Funcionalidades

### Cuenta y onboarding

- Registro e inicio de sesión con email y contraseña.
- Recuperación de contraseña con un link por email, válido 24 horas y de un solo uso.
- Una cuenta equivale a una profesional y a un negocio.
- Onboarding con nombre del negocio, rubros (Uñas, Pestañas y Cejas) y selección de servicios iniciales.
- Catálogo de 21 servicios precargados con duraciones estimadas y precios vacíos.
- Aislamiento de datos: todas las consultas del panel se filtran por el negocio de la profesional autenticada.

### Servicios

- Alta, edición, archivado y reactivación de servicios.
- Listado agrupado por rubro con búsqueda instantánea por nombre o rubro.
- “Agregar acá” precarga el rubro elegido desde cada tarjeta.
- Cada servicio pertenece a uno de los rubros del negocio.
- Duración editable y precio opcional.
- El servicio archivado deja de ofrecerse en turnos nuevos, pero conserva su historial.

### Clientes

- Alta, edición, búsqueda, archivado y reactivación.
- Ficha 360 con teléfono, email, notas, próximos turnos, historial, total facturado, total cobrado, últimos pagos y servicio habitual.
- “Nuevo turno” desde la ficha precarga cliente, servicio habitual y fecha sugerida.
- Los turnos y los clientes archivados no se borran.

### Horarios y disponibilidad

- Bloques de atención por día de la semana, con varios bloques por día.
- Los espacios entre bloques funcionan como descansos.
- Días libres por rango de fechas, con motivo opcional.
- Horario sugerido para empezar rápido.
- Copiar el horario del lunes a martes–viernes sin duplicar bloques existentes.
- Total de horas por semana visible en el formulario.
- Disponibilidad calculada en pasos de 15 minutos, respetando duración del servicio, bloques, descansos, días libres y turnos existentes.

### Turnos y agenda

- Alta y edición de turnos con un cliente y un servicio por turno.
- Validación de que el turno entre completo en un bloque y no se superponga con otro.
- Snapshot de nombre de servicio, duración y precio al crear el turno.
- Estados: programado, completado, cancelado y no asistió.
- Confirmación de asistencia: sin confirmar, confirmada o sin respuesta, con mensaje listo para WhatsApp y acción rápida en la tarjeta del día.
- Filtros de agenda por confirmación y por recordatorio, con el estado guardado en la URL.
- Acciones para completar, cancelar, marcar ausencia y reabrir turnos cancelados o con ausencia.
- Vista semanal y vista diaria con accesos a la ficha del turno.
- La agenda diaria es una línea de tiempo accionable: completar, cancelar, marcar ausencia, reabrir y recordar sin salir del día, con actualizaciones por HTMX dentro de cada tarjeta.
- Panel de disponibilidad con actualización por HTMX, sin recargar la página.
- Recordatorio manual: Elaris arma el mensaje y lo copia para enviarlo por WhatsApp. No hay integración con la API de WhatsApp.
- Página de recordatorios con los turnos del día siguiente, cantidad pendiente y recordada, envío por WhatsApp, preview del email (asunto, destinatario y cuerpo), canal del envío y reenvío manual.
- El WhatsApp del negocio se agrega al final del mensaje para que el cliente pueda responder.
- Recordatorios automáticos por email: el comando `send_appointment_reminders` envía el mismo texto a los turnos programados del día elegido y marca `reminded_at` solo si el envío fue exitoso.

### Cobros

- Varios cobros por turno (seña y saldo), cada uno con monto, medio de pago, tipo y nota opcional.
- Estados de cobro: sin registrar, pendiente, seña y pagado, calculados sobre el total cobrado.
- El monto no puede superar el saldo pendiente del turno.
- Cobro rápido desde la agenda diaria: sugiere el saldo pendiente, recuerda el último medio de pago y permite anular con motivo y confirmación sin salir del día.
- Cada cobro queda en el historial del turno; se puede sumar otro sin borrar los anteriores.
- Un cobro cargado por error se anula con motivo: queda en el historial tachado, deja de sumar al total y registra fecha y usuario que lo anuló. Después se puede cargar el cobro correcto.
- El cobro es independiente del ingreso facturado: el resumen de ingresos sigue calculándose por el precio de los turnos completados.

### Panel e ingresos

- Panel con centro “Qué hacer hoy”: turnos sin confirmar, sin recordar, saldos pendientes y clientas para recontactar, cada uno con link a la acción filtrada.
- Panel con turnos del día, próximos turnos, clientes activos, ingresos del mes, servicios y checklist de puesta en marcha.
- Aviso de recordatorios de mañana con acceso a la página de recordatorios.
- Ingresos por día, semana o mes, con comparación contra el período anterior y detalle por rubro y servicio.
- Solo los turnos completados con precio suman ingresos.
- Los turnos cancelados o marcados como “no asistió” no suman.
- Cierre de caja diario con snapshot de facturado, cobrado, pendiente, diferencia de efectivo y nota libre. Se actualiza el mismo día en vez de duplicarse.
- Guía “Cómo usar Elaris” con el flujo diario, atajos y límites del MVP.
- Barra inferior móvil con Hoy, Clientes, Cobrar y Recordatorios, avisos tipo toast y link para saltar al contenido.

## Stack

- Python 3.13
- Django 5.2 LTS
- PostgreSQL en producción, SQLite como fallback local
- Vercel como hosting y Neon como PostgreSQL administrado en producción
- Tailwind CSS 4
- HTMX
- Gunicorn y WhiteNoise para producción

## Desarrollo local

### 1. Dependencias de Python

El proyecto usa `uv` para manejar el entorno. Si no lo tenés:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Crear el entorno e instalar dependencias:

```bash
~/.local/bin/uv venv --python 3.13 .venv
~/.local/bin/uv pip install --python .venv/bin/python -r requirements-dev.txt
```

### 2. Variables de entorno

```bash
cp .env.example .env
```

Para desarrollo alcanza con los valores por defecto: `.env.example` incluye `DJANGO_DEBUG=1`. Si no configurás `DATABASE_URL`, se usa SQLite. Sin `.env`, `DEBUG` es `False` a propósito y la app exige la configuración de producción; para comandos locales podés pasar `DJANGO_DEBUG=1` delante del comando.

### 3. Base de datos

```bash
.venv/bin/python manage.py migrate
```

El catálogo se carga automáticamente con la migración `catalog.0002_seed_catalog`.

Para entrar al admin:

```bash
.venv/bin/python manage.py createsuperuser
```

### 4. Frontend

```bash
npm install
npm run css:build
```

Para desarrollar con recarga de estilos:

```bash
npm run css:watch
```

Si cambiás clases de Tailwind en templates o JS, volvé a correr `npm run css:build` antes de cerrar el cambio.

### 5. Correr la app

```bash
.venv/bin/python manage.py runserver 0.0.0.0:8000
```

Abrí `http://localhost:8000/`. Si estás en Windows con WSL y `localhost` no resuelve, probá con la IP de WSL, por ejemplo `http://192.168.226.254:8000/` (la IP puede cambiar). En desarrollo, `DEBUG=1` permite ese acceso; en producción configurá `DJANGO_ALLOWED_HOSTS`.

## Rutas principales

- `/` landing
- `/cuenta/crear/` registro
- `/cuenta/ingresar/` login
- `/onboarding/` armado del espacio
- `/panel/` panel principal
- `/panel/cierre-de-caja/` cierre de caja diario
- `/panel/ayuda/` guía de uso
- `/panel/agenda/` agenda semanal
- `/panel/agenda/dia/` agenda diaria
- `/panel/recordatorios/` recordatorios y mensajes para WhatsApp
- `/panel/agenda/turnos/nuevo/` nuevo turno
- `/panel/clientes/` clientes
- `/panel/servicios/` servicios
- `/panel/horarios/` horarios y días libres
- `/panel/ingresos/` ingresos
- `/admin/` administración
- `/health/` health check
- `/internal/cron/recordatorios` cron de recordatorios (GET con `CRON_SECRET`)

## Pruebas y calidad

```bash
.venv/bin/python manage.py test
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/python manage.py makemigrations --check --dry-run
npm run css:build
```

La suite incluye tests de onboarding, servicios, clientes, horarios, disponibilidad, turnos, estados, confirmación, recordatorios manuales y automáticos, cron de recordatorios, UI/HTMX de la agenda diaria, filtros de agenda, cobros y su anulación, migración de cobros, exports, backup, ingresos por período, cierre de caja, ayuda, aislamiento entre negocios y rutas protegidas.

Los mismos cheques corren automáticamente en GitHub Actions (`.github/workflows/ci.yml`) en cada push a `main` y en cada PR: tests, `ruff`, migraciones al día y `check --deploy` con un entorno de producción simulado.

### Recordatorios automáticos

El comando usa los turnos programados, con cliente que tenga email y sin `reminded_at`. El texto del email es el mismo que se muestra para WhatsApp (`reminder_text`). Cada turno guarda `reminder_channel` (`manual`, `email` o vacío) para que la página de recordatorios muestre cómo se marcó y cuándo; el botón “Reenviar email” usa el mismo servicio y actualiza el canal.

```bash
# Ver qué se enviaría, sin enviar ni marcar
.venv/bin/python manage.py send_appointment_reminders --dry-run

# Mañana (por defecto)
.venv/bin/python manage.py send_appointment_reminders

# Otro día: 0 = hoy, 2 = pasado mañana
.venv/bin/python manage.py send_appointment_reminders --days 2
```

Si un email falla, el turno queda sin marcar y el comando lo informa en stderr. Para que los emails lleguen hace falta SMTP configurado, como se describe abajo.

### Cron en Vercel

`vercel.json` programa `GET /internal/cron/recordatorios` todos los días a las `09:00 UTC` (`06:00` en Argentina). El endpoint llama al mismo servicio que el comando y devuelve un JSON con `sent`, `skipped` y `failed`. Como los turnos ya marcados se excluyen, un reintento o una ejecución duplicada no envía dos veces.

En el proyecto de Vercel hay que agregar una variable de entorno `CRON_SECRET` en Production con una cadena aleatoria de al menos 16 caracteres (solo letras y números). Vercel la envía sola como `Authorization: Bearer <CRON_SECRET>`; el endpoint responde `401` si no coincide y `503` si la variable no está configurada. No hace falta guardar ese valor en GitHub ni en el repositorio. Si se usa otro hosting, se puede correr el management command con su propio cron/systemd timer.

## PostgreSQL en producción

En producción la app exige `DATABASE_URL`; SQLite queda reservado para desarrollo local. Configurar en el entorno:

```bash
DATABASE_URL=postgres://usuario:clave@host:5432/elaris
DJANGO_SECRET_KEY=una-clave-larga-y-segura
DJANGO_DEBUG=0
DJANGO_ALLOWED_HOSTS=tu-dominio.com
DJANGO_CSRF_TRUSTED_ORIGINS=https://tu-dominio.com
```

Luego:

```bash
.venv/bin/python manage.py migrate
.venv/bin/python manage.py collectstatic --noinput
gunicorn config.wsgi:application
```

La migración `agenda.0003_exclude_overlapping_appointments` agrega la extensión `btree_gist` y una restricción `EXCLUDE` para impedir turnos superpuestos a nivel de base. El usuario de la base necesita permisos para crear la extensión o un administrador debe crearla antes de migrar. Si ya existen turnos superpuestos, la migración va a fallar hasta resolverlos.

### Vercel + Neon

El proyecto `elaris` en Vercel usa el preset Django y una base PostgreSQL de Neon conectada desde el Marketplace. En Vercel el sistema de archivos es de solo lectura: SQLite no puede usarse en producción porque falla al guardar usuarios, sesiones, turnos y cobros.

La integración de Neon inyecta `DATABASE_URL` (pooled). El dominio público es `https://studioelaris.vercel.app`. Además hay que configurar en Production:

```bash
DJANGO_SECRET_KEY=una-clave-larga-y-segura
DJANGO_DEBUG=0
DJANGO_ALLOWED_HOSTS=studioelaris.vercel.app,elaris-six-bice.vercel.app,elaris-th208.vercel.app
DJANGO_CSRF_TRUSTED_ORIGINS=https://studioelaris.vercel.app,https://elaris-six-bice.vercel.app,https://elaris-th208.vercel.app
CRON_SECRET=una-cadena-aleatoria-de-letras-y-numeros
```

Para aplicar migraciones a la base de producción desde una copia local:

```bash
npx vercel env pull .env.production --environment=production
set -a
source .env.production
set +a
.venv/bin/python manage.py migrate
```

Después de cambiar el modelo, generá y commiteá la migración, aplicála en producción y volvé a desplegar. Con `DJANGO_DEBUG=0`, la app no arranca a propósito si falta `DJANGO_SECRET_KEY`, `DATABASE_URL`, `DJANGO_ALLOWED_HOSTS` o `DJANGO_CSRF_TRUSTED_ORIGINS`, o si `DJANGO_ALLOWED_HOSTS` incluye `*`.

### Email: recuperación y recordatorios

La recuperación de contraseña y los recordatorios automáticos necesitan un proveedor SMTP en producción. Sin configurarlo, Django usa el backend de consola: los mensajes se escriben en los logs y no llegan a nadie. El check `elaris.W001` avisa de esa situación en `manage.py check --deploy`.

Variables necesarias en Production:

```bash
DJANGO_EMAIL_HOST=smtp-relay.brevo.com
DJANGO_EMAIL_PORT=587
DJANGO_EMAIL_HOST_USER=el-usuario-smtp-que-muestra-brevo
DJANGO_EMAIL_HOST_PASSWORD=tu-clave-smtp
DJANGO_EMAIL_USE_TLS=1
DEFAULT_FROM_EMAIL=Elaris <tu@email.com>
```

Opciones:

- **Brevo** (recomendado si todavía no hay dominio): plan free, verificás un email como remitente y generás una clave SMTP. El usuario SMTP es el que muestra Brevo en **Transactional → SMTP & API** (suele terminar en `@smtp-brevo.com`), no tu email de login. Permite enviar a cualquier destinatario.
- **Resend** (recomendado con dominio propio): verificás el dominio y usás `smtp.resend.com`, usuario `resend` y la API key como clave.
- **Gmail**: `smtp.gmail.com`, puerto 587, tu email y una contraseña de aplicación.

El remitente de `DEFAULT_FROM_EMAIL` tiene que estar verificado en el proveedor. El link usa el host de la request, así que funciona igual en Vercel o en un dominio propio. `DJANGO_PASSWORD_RESET_TIMEOUT` define la vigencia en segundos (86400 por defecto).

## Documentación

- `docs/DECISIONS.md`: decisiones de producto, datos, catálogo y brand.

## Backlog de UX

Ideas que resolversían una tarea repetida, pero que todavía no se implementaron para no agregar ruido:

- Lista de espera para avisar a clientas cuando queda un hueco por una cancelación.
- Buscador global con `Ctrl+K` para clientes, servicios y turnos.
- Montos rápidos al cobrar (precio completo, 50%, último monto usado).
- Comparativa visual de ingresos con el período anterior (barras, no gráficos decorativos).
- Ayuda contextual por pantalla con un link directo a la sección correspondiente de la guía.

## Fuera del MVP

- Cuentas de clientes o login de clientes.
- Reserva online, links de cancelación o reprogramación y páginas públicas.
- Branding por negocio, logo propio, galería o temas personalizados.
- Mercado Pago, cobros online, suscripciones, planes y límites.
- Equipo, múltiples profesionales por negocio o múltiples negocios por cuenta.
- Reseñas, promociones, fidelidad y analítica avanzada.
- Integración con la API de WhatsApp; el recordatorio por WhatsApp es manual, el automático es por email.
- Directorio público de profesionales.
