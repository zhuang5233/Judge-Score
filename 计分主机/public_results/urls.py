from django.urls import path,re_path
from django.contrib.staticfiles.views import serve
from . import views

urlpatterns=[path("live/api/check/",views.check),path("live/api/feeds/<str:code>/",views.ingest),
             path("live/<str:code>/",views.board),path("live/<str:code>/data/",views.data),path("live/<str:code>/events/",views.events),
             re_path(r"^live/static/(?P<path>competition/(?:styles\.css|competition\.css|fis-theme\.css|public-board\.(?:css|js)|brand/(?:yiwei-logo\.png|favicon-64\.png)))$",serve,{"insecure":True})]
