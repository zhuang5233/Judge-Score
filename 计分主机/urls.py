from django.contrib import admin
from django.urls import include, path, re_path
from django.contrib.staticfiles.views import serve
from competition.host_login import HostLogin,workspace_entry
from competition.field_terminal import session_state
from competition.views import action,results_csv,viewer
from competition.reports import bulletin
from competition.live import events
from competition.ranking import advance,correct_standings
from competition.pairing import issue,redeem,replay_access,join
from competition.imports import roster
from competition.startlists import issue_startlist,startlist,draw
from competition.teams import team_entry
from competition.setup import setup
from competition.library import archive,export_events,import_events
from competition.book import assemble
from competition.registration import edit as registration_edit,upload as registration_upload
from django.contrib.auth.views import LoginView,LogoutView
from competition import meetings,declarations,lineups,deletion
from competition import registration as athletes
from competition import meeting_athletes, directory

from competition import dd_management, team_declarations, run_state
from competition import cloud_publish,network_settings,online_entries

urlpatterns=[
    path("meet/<int:pk>/pool/",directory.pool),
    path("meet/<int:pk>/pool/template/",directory.pool,{"download":True}),
    path("round/<int:pk>/allocation/",directory.pool,{"allocation":True}),
    path("round/<int:pk>/athletes/",meeting_athletes.manage),
    path("round/<int:pk>/athletes/template/",meeting_athletes.manage,{"download":True}),
    path("network/",network_settings.save),
    path("event/<int:pk>/online-entry/",online_entries.configure),
    path("round/<int:pk>/online-candidates/",online_entries.upload_candidates),
    path("round/<int:pk>/online-candidates/template/",athletes.template,{"candidate":True}),
    path("event/<int:pk>/graphics/",cloud_publish.graphics),
    path("cloud/configure/",cloud_publish.configure),path("cloud/check/",cloud_publish.check),
    path("event/<int:pk>/public-feed/",cloud_publish.toggle),path("event/<int:pk>/public-feed/status/",cloud_publish.state),
    path("", include("competition.print_urls")),
    path("terminal-session/",session_state),
    path("round/<int:pk>/control/",run_state.control),
    re_path(r"^(?P<code>[0-9]{8})/?$",join),
    path("join/",join),
    path("round/<int:pk>/difficulty/",dd_management.manage),
    path("round/<int:pk>/team-access/",team_declarations.share),
    path("team-declare/<uuid:token>/",team_declarations.portal),
    path("host/", HostLogin.as_view()),
    path("round/<int:pk>/entries/template/",athletes.template),
    path("round/<int:pk>/entries/<int:entry>/delete/",athletes.remove),
    path("round/<int:pk>/members/<str:entry>/",athletes.edit,{"member":True}),
    path("round/<int:pk>/members/<str:entry>/delete/",athletes.remove,{"member":True}),
    path("round/<int:pk>/viewer/",viewer),path("round/<int:pk>/lineup/",lineups.lineup),path("round/<int:pk>/standings/",correct_standings),path("round/<int:pk>/declarations/",declarations.declarations),path("round/<int:pk>/assign/",declarations.assign),path("library/<int:pk>/delete/",deletion.remove),path("meet/<int:pk>/delete/",deletion.remove,{"whole":True}),path("meet/new/",meetings.meeting),path("meet/<int:pk>/",meetings.meeting),path("round/<int:pk>/switch/",meetings.switch),path("admin/login/",LoginView.as_view(template_name="competition/login.html",next_page="/")),path("sign-out/",LogoutView.as_view(next_page="/")),path("round/<int:pk>/entries/new/",registration_edit),path("round/<int:pk>/entries/import/",registration_upload),path("round/<int:pk>/entries/<int:entry>/",registration_edit),path("event/<int:pk>/book/",assemble),path("library/export/",export_events),path("library/import/",import_events),path("library/<int:pk>/archive/",archive),path("setup/new/",setup),path("setup/draft/<int:draft>/",setup),path("setup/event/<int:pk>/",setup),path("round/<int:pk>/draw/",draw),path("round/<int:pk>/teams/",team_entry),path("replay-access/",replay_access),path("round/<int:pk>/startlist/",issue_startlist),path("startlist/<int:pk>.<str:fmt>",startlist),path("round/<int:pk>/roster/",roster),path("pair/<str:token>/",redeem),path("event/<int:pk>/issue/",issue),path("round/<int:pk>/advance/",advance),path("live/<int:pk>/",events),path("bulletin/<int:pk>.<str:fmt>",bulletin),path("",workspace_entry),path("results/<int:pk>.csv",results_csv),path("admin/",admin.site.urls),path("attempt/<int:pk>/",action),path("static/<path:path>",serve,{"insecure":True})]
