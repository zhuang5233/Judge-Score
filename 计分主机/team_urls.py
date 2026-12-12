from django.http import HttpResponse
from django.urls import path, re_path
from django.contrib.staticfiles.views import serve
from competition.team_declarations import portal

from competition.field_terminal import home,replay,session_state
from competition.pairing import join,redeem
from competition.views import action,viewer
from competition.live import events

urlpatterns=[
    path("terminal-session/",session_state),
    path("",home),
    re_path(r"^(?P<code>[0-9]{8})/?$",join),
    path("join/",join),
    path("pair/<str:token>/",redeem),
    path("attempt/<int:pk>/",action),
    path("live/<int:pk>/",events),
    path("round/<int:pk>/viewer/",viewer),
    re_path(r"^(?P<resource>replay-view/|assets/[a-zA-Z0-9._-]+\.(?:css|js)|scoring-replay/(?:state|events|clip/[a-zA-Z0-9_-]+|whep(?:/[a-zA-Z0-9-]+)?))$",replay),
    path("team-declare/<uuid:token>/",portal),
    path("terminal-health/",lambda request: HttpResponse("aerial-terminal-portal",content_type="text/plain")),
    path("team-health/",lambda request: HttpResponse("aerial-team-portal",content_type="text/plain")),
    re_path(r"^static/(?P<path>competition/(?:styles\.css|fis-theme\.css|competition\.css|host\.css|declaration\.js|team-grid\.js|terminal-live\.js|form-feedback\.(?:js|css)|terminal-replay\.js|terminal-replay\.css|brand/(?:yiwei-logo\.png|yiwei-icon\.png|favicon-64\.png|apple-touch-icon\.png)))$",serve,{"insecure":True}),
]
