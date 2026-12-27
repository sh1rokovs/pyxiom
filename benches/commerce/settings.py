"""Settings for isolated, disposable Django shops. Only the report route is mounted."""

import os

PROJECT = os.environ["PYXIOM_SHOP"]
SECRET_KEY = os.environ["PYXIOM_SHOP_SECRET"]
ALLOWED_HOSTS = ["127.0.0.1"]
ROOT_URLCONF = "benches.commerce.views"
USE_TZ = True
TIME_ZONE = "GMT"
STATIC_URL = "/static/"
DEFAULT_AUTO_FIELD = "django.db.models.AutoField"
MIDDLEWARE = [
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
]
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": "127.0.0.1",
        "PORT": os.environ["PYXIOM_DB_PORT"],
        "USER": "shop",
        "PASSWORD": os.environ["PYXIOM_DB_PASSWORD"],
        "NAME": PROJECT,
        "TIME_ZONE": "GMT",
        "OPTIONS": {"pool": {"min_size": 1, "max_size": 8, "timeout": 8}},
    }
}
if PROJECT == "oscar":
    import oscar  # type: ignore[import-untyped]
    from oscar import defaults

    globals().update({k: v for k, v in vars(defaults).items() if k.startswith("OSCAR_")})
    INSTALLED_APPS = list(oscar.INSTALLED_APPS)
    SITE_ID = 1
    HAYSTACK_CONNECTIONS = {"default": {"ENGINE": "haystack.backends.simple_backend.SimpleEngine"}}
    TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True}]
    ORDER_MODEL = "order.Order"
    TOTAL_FIELD = "total_incl_tax"
elif PROJECT == "salesman":
    INSTALLED_APPS = [
        "django.contrib.auth",
        "django.contrib.contenttypes",
        "django.contrib.sessions",
        "salesman.core",
        "salesman.basket",
        "salesman.orders",
        "salesman.checkout",
    ]
    ORDER_MODEL = "salesmanorders.Order"
    TOTAL_FIELD = "total"
else:
    raise ValueError(PROJECT)

if os.environ.get("PYXIOM_STACK", "django") != "django":
    INSTALLED_APPS.append("rest_framework")
    REST_FRAMEWORK = {
        "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
        "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
        "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    }
