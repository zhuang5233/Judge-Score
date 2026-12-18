from django.urls import path,re_path
from django.contrib.staticfiles.views import serve
from django.views.decorators.cache import cache_control
from . import entries,views,graphics

graphics_path="live/graphics/<str:code>/<str:role>/<str:token>/"
urlpatterns=[path("live/api/graphics/<str:code>/",graphics.manage),
             path(graphics_path,graphics.page),
             path(graphics_path+"state/",graphics.state),
             path(graphics_path+"take/",graphics.take),
             path(graphics_path+"units/",graphics.save_units),
             path(graphics_path+"events/",graphics.events),
             path("live/api/entry/",entries.available),
             path("live/api/entry/events/",entries.entry_events),
             path("live/entry/<uuid:code>/<str:token>/receipt/<uuid:operation>/events/",entries.receipt_events),
             path("live/api/entry/<uuid:code>/exchange/",entries.exchange),
             path("live/entry/<uuid:code>/<str:token>/",entries.portal),
             path("live/entry/<uuid:code>/<str:token>/status/",entries.state),
             path("live/entry/<uuid:code>/<str:token>/receipt/<uuid:operation>/",entries.receipt),
             path("live/api/check/",views.check),path("live/api/feeds/<str:code>/",views.ingest),
             path("live/<str:code>/",views.board),path("live/<str:code>/data/",views.data),path("live/<str:code>/events/",views.events),
             re_path(r"^live/static/(?P<path>competition/graphics-fonts/(?:SourceHanSansCN-VF\.woff2|barlow-(?:semi-)?condensed-latin-(?:600-normal|700-normal|800-italic)\.woff2|(?:SourceHanSans|barlow-(?:semi-)?condensed)-OFL\.txt))$",
                     cache_control(public=True, max_age=2592000)(serve),{"insecure":True}),
             re_path(r"^live/static/(?P<path>competition/(?:styles\.css|competition\.css|fis-theme\.css|(?:public-board|public-entry)\.(?:css|js)|brand/(?:yiwei-logo\.png|favicon-64\.png)))$",serve,{"insecure":True})]
