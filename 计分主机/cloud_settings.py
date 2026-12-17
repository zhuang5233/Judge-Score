import os
from pathlib import Path
BASE_DIR=Path(__file__).resolve().parent
SECRET_KEY=os.environ["YIWEI_CLOUD_SECRET"]
INGEST_TOKEN=os.environ["YIWEI_INGEST_TOKEN"]
DEBUG=False
ALLOWED_HOSTS=os.environ.get("YIWEI_HOSTS","localhost,127.0.0.1").split(",")
INSTALLED_APPS=["django.contrib.staticfiles","public_results"]
MIDDLEWARE=["django.middleware.security.SecurityMiddleware"]
ROOT_URLCONF="public_results.urls"
TEMPLATES=[dict(BACKEND="django.template.backends.django.DjangoTemplates",DIRS=[BASE_DIR/"competition/templates"],APP_DIRS=True,OPTIONS={"libraries":{"assets":"competition.templatetags.assets"}})]
DATABASES={"default":{"ENGINE":"django.db.backends.sqlite3","NAME":os.environ["YIWEI_CLOUD_DB"],"OPTIONS":{"timeout":10,"transaction_mode":"IMMEDIATE","init_command":"PRAGMA journal_mode=WAL;"}}}
STATIC_URL="/live/static/"
STATICFILES_DIRS=[BASE_DIR/"competition/static"]
LANGUAGE_CODE="zh-hans"
TIME_ZONE="Asia/Shanghai"
USE_TZ=True
DEFAULT_AUTO_FIELD="django.db.models.BigAutoField"
CSRF_COOKIE_SECURE=any(host not in ("localhost","127.0.0.1") for host in ALLOWED_HOSTS)
CSRF_COOKIE_PATH="/live/entry/"
SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO","https")
SECURE_CONTENT_TYPE_NOSNIFF=True
SECURE_REFERRER_POLICY="same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY="same-origin"
DATA_UPLOAD_MAX_MEMORY_SIZE=8*1024*1024
