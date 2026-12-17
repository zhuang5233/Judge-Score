from django.urls import path,re_path
from django.contrib.staticfiles.views import serve
from . import entries,views

urlpatterns=[path("live/api/entry/",entries.available),
             path("live/api/entry/<uuid:code>/exchange/",entries.exchange),
             path("live/entry/<uuid:code>/<str:token>/",entries.portal),
             path("live/entry/<uuid:code>/<str:token>/status/",entries.state),
             path("live/entry/<uuid:code>/<str:token>/receipt/<uuid:operation>/",entries.receipt),
             path("live/api/check/",views.check),path("live/api/feeds/<str:code>/",views.ingest),
             path("live/<str:code>/",views.board),path("live/<str:code>/data/",views.data),path("live/<str:code>/events/",views.events),
             re_path(r"^live/static/(?P<path>competition/(?:styles\.css|competition\.css|fis-theme\.css|(?:public-board|public-entry)\.(?:css|js)|brand/(?:yiwei-logo\.png|favicon-64\.png)))$",serve,{"insecure":True})]
