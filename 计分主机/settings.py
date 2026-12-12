import os
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parent
SECRET_KEY = os.environ["AE_SECRET_KEY"]
DEBUG = False
ALLOWED_HOSTS = ["localhost","127.0.0.1"]
if os.getenv("AE_LAN_HOST"):
    ALLOWED_HOSTS.append(os.environ["AE_LAN_HOST"])
    CSRF_TRUSTED_ORIGINS=["https://"+os.environ["AE_LAN_HOST"]]
    SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO","https")
    SESSION_COOKIE_SECURE=True
    CSRF_COOKIE_SECURE=True

INSTALLED_APPS = ["django.contrib.admin","django.contrib.auth","django.contrib.contenttypes","django.contrib.sessions","django.contrib.messages","django.contrib.staticfiles","competition"]
MIDDLEWARE = ["django.middleware.security.SecurityMiddleware","competition.team_network.TerminalScope","django.contrib.sessions.middleware.SessionMiddleware","django.middleware.common.CommonMiddleware","django.middleware.csrf.CsrfViewMiddleware","django.contrib.auth.middleware.AuthenticationMiddleware","django.contrib.messages.middleware.MessageMiddleware","django.middleware.clickjacking.XFrameOptionsMiddleware"]
TEMPLATES = [dict(BACKEND="django.template.backends.django.DjangoTemplates",APP_DIRS=True,OPTIONS={"context_processors":["django.template.context_processors.request","django.contrib.auth.context_processors.auth","django.contrib.messages.context_processors.messages"]})]
DATABASES = {"default":{"ENGINE":"django.db.backends.postgresql","NAME":os.getenv("PGDATABASE","aerial_competition"),"HOST":os.getenv("PGHOST",""),"PORT":os.getenv("PGPORT","5432")}}
ROOT_URLCONF="urls"
STATIC_URL="/static/"
STATIC_ROOT=BASE_DIR/"staticfiles"
LANGUAGE_CODE="zh-hans"
TIME_ZONE="Asia/Shanghai"
DEFAULT_AUTO_FIELD="django.db.models.BigAutoField"

REPLAY_NAMESPACE=os.getenv("PGDATABASE","aerial_competition")
