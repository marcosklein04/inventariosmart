"""Configuración. Los valores salen de variables de entorno o de `.env` (ver `.env.example`)."""

import base64
import json
from pathlib import Path

import environ
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
env = environ.Env()
env.read_env(BASE_DIR / ".env")

DEBUG = env.bool("DEBUG", False)
SECRET_KEY = env("SECRET_KEY")


def lista(nombre, predeterminada):
    valores = env.str(nombre, predeterminada).split(",")
    return [v.strip() for v in valores if v.strip()]


ALLOWED_HOSTS = lista("ALLOWED_HOSTS", "localhost,127.0.0.1")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    "rest_framework",
    "inventario",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "inventario.middleware.CorsMiddleware",
    "inventario.middleware.TenantMiddleware",
    "inventario.middleware.LimiteMiddleware",
]
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
APPEND_SLASH = False

# `default` entra con app_api, sujeto a la seguridad por fila. `duenio` es sólo para `migrate`.
DATABASES = {
    "default": {
        **env.db_url("DATABASE_URL"),
        # Un pedido es una transacción: se guarda todo o nada, y en ella rige el comercio (tenant.py).
        "ATOMIC_REQUESTS": True,
        "CONN_MAX_AGE": env.int("CONN_MAX_AGE", 60),
        "CONN_HEALTH_CHECKS": True,
    },
}
if env.str("DIRECT_URL", ""):
    DATABASES["duenio"] = env.db_url("DIRECT_URL")

# Guarda los límites de uso. Con las 300 entradas que trae Django, unas pocas direcciones alcanzan para
# que se borren las cuentas de las demás.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "OPTIONS": {"MAX_ENTRIES": 100_000},
    }
}

LANGUAGE_CODE = "es-ar"
TIME_ZONE = "America/Argentina/Buenos_Aires"
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
# Una remarcación o una importación de 5.000 productos entra en 2 MB.
DATA_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024

# Para los correos y el admin.
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]

# Admin de Django. Va bajo /api/ porque nginx ya le pasa esa ruta a la API. ADMIN_URL cambia la
# dirección: una difícil de adivinar le ahorra intentos de ingreso.
ADMIN_URL = env.str("ADMIN_URL", "admin").strip("/")
STATIC_URL = "/api/estaticos/"
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = not DEBUG
SESSION_COOKIE_HTTPONLY = True

REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": ["inventario.formato.Json"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "EXCEPTION_HANDLER": "inventario.errores.manejador",
    "UNAUTHENTICATED_USER": None,
    "NON_FIELD_ERRORS_KEY": "_",
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"linea": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
    "handlers": {"consola": {"class": "logging.StreamHandler", "formatter": "linea"}},
    "root": {"handlers": ["consola"], "level": env.str("LOG_LEVEL", "info").upper()},
}

CORS_ORIGINS = lista("CORS_ORIGINS", "http://localhost:5173")
WEB_URL = env.str("WEB_URL", "http://localhost:5173")
CSRF_TRUSTED_ORIGINS = [WEB_URL]

# Correo: sin EMAIL_URL, los envíos sólo se escriben en la consola.
CORREO_CONFIGURADO = bool(env.str("EMAIL_URL", ""))
vars().update(env.email_url_config(env.str("EMAIL_URL", "") or "consolemail://"))
DEFAULT_FROM_EMAIL = env.str("MAIL_FROM", "InventarioSmart <no-responder@localhost>")
EMAIL_TIMEOUT = 10

# Indicadores oficiales (HU-15).
INDEC_API_URL = env.str("INDEC_API_URL", "https://apis.datos.gob.ar/series/api")
BCRA_API_URL = env.str("BCRA_API_URL", "https://api.bcra.gob.ar/estadisticas/v4.0")

# Asistente (HU-08): sin clave, responde que no está disponible.
ANTHROPIC_API_KEY = env.str("ANTHROPIC_API_KEY", "").strip()
ANTHROPIC_MODEL = env.str("ANTHROPIC_MODEL", "claude-sonnet-5")
ASISTENTE_LIMITE_DIARIO = env.int("ASISTENTE_LIMITE_DIARIO", 20)
# Por comercio y por mes: lo que cuesta la IA queda debajo de lo que paga el plan Premium.
ASISTENTE_LIMITE_MENSUAL = env.int("ASISTENTE_LIMITE_MENSUAL", 300)
# Los de arriba son por comercio; este, entre todos: acota lo que se gasta en un día.
ASISTENTE_LIMITE_GLOBAL = env.int("ASISTENTE_LIMITE_GLOBAL", 2000)
if min(ASISTENTE_LIMITE_DIARIO, ASISTENTE_LIMITE_MENSUAL, ASISTENTE_LIMITE_GLOBAL) < 1:
    raise ImproperlyConfigured(
        "ASISTENTE_LIMITE_DIARIO, ASISTENTE_LIMITE_MENSUAL y ASISTENTE_LIMITE_GLOBAL deben ser 1 o más"
    )

# Cobro de los planes con Mercado Pago (pagos.py). Sin token, no se puede subir de plan.
MERCADOPAGO_ACCESS_TOKEN = env.str("MERCADOPAGO_ACCESS_TOKEN", "").strip()
# La "clave secreta" de las notificaciones: sin ella se rechazan todos los avisos.
MERCADOPAGO_WEBHOOK_SECRET = env.str("MERCADOPAGO_WEBHOOK_SECRET", "").strip()
MERCADOPAGO_API_URL = env.str("MERCADOPAGO_API_URL", "https://api.mercadopago.com")

# Tiendas online (HU-20). Cifra las credenciales guardadas; sin ella no se ofrece ninguna. Si
# cambia, las tiendas se tienen que volver a conectar.
TOKENS_KEY = env.str("TOKENS_KEY", "").strip()
if TOKENS_KEY and len(TOKENS_KEY) < 32:
    raise ImproperlyConfigured("TOKENS_KEY debe tener al menos 32 caracteres")
# Tienda Nube y Mercado Libre piden además los datos de la aplicación creada en cada una.
# WooCommerce no: cada dueño pega unas claves creadas en su WordPress.
TIENDANUBE_APP_ID = env.str("TIENDANUBE_APP_ID", "").strip()
TIENDANUBE_CLIENT_SECRET = env.str("TIENDANUBE_CLIENT_SECRET", "").strip()
TIENDANUBE_API_URL = env.str("TIENDANUBE_API_URL", "https://api.tiendanube.com/2026-11")
TIENDANUBE_APPS_URL = env.str("TIENDANUBE_APPS_URL", "https://www.tiendanube.com/apps")
MERCADOLIBRE_APP_ID = env.str("MERCADOLIBRE_APP_ID", "").strip()
MERCADOLIBRE_CLIENT_SECRET = env.str("MERCADOLIBRE_CLIENT_SECRET", "").strip()
MERCADOLIBRE_API_URL = env.str("MERCADOLIBRE_API_URL", "https://api.mercadolibre.com")
MERCADOLIBRE_AUTH_URL = env.str("MERCADOLIBRE_AUTH_URL", "https://auth.mercadolibre.com.ar")
# Dirección pública de la API, para los avisos de Tienda Nube. Sin definir, la de la web.
API_URL = env.str("API_URL", "") or WEB_URL


def _proyecto_firebase():
    # Sirve la credencial de la versión anterior (JSON en base64); sólo se usa el nombre del proyecto.
    cuenta = env.str("FIREBASE_SERVICE_ACCOUNT_JSON", "")
    return json.loads(base64.b64decode(cuenta))["project_id"] if cuenta else ""


FIREBASE_PROJECT_ID = env.str("FIREBASE_PROJECT_ID", "") or _proyecto_firebase()
VERIFICADOR_TOKEN = "inventario.firebase.verificar"
