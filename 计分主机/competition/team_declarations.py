import http.client
import os
from .team_network import lan_address
import uuid
from urllib.parse import urlencode

from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import get_user_model
from django.db import transaction
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from .declarations import Conflict, save_declaration
from .difficulty import event_table
from .models import Attempt, Declaration, Event, Round, TeamDeclarationAccess
from .registration import entries, group_sex
from .teams import roster_for


def portal_origin(health_path="/team-health/",expected=b"aerial-team-portal"):
    if os.getenv("AE_LAN_HOST"): return "https://"+os.environ["AE_LAN_HOST"]
    ip=lan_address()
    if not ip: return ""
    port=int(os.getenv("AE_TEAM_PORT","8476"))
    check=http.client.HTTPConnection("127.0.0.1",port,timeout=0.4)
    try:
        check.request("GET",health_path)
        response=check.getresponse()
        if response.status!=200 or response.read(32)!=expected: return ""
    except (OSError,http.client.HTTPException): return ""
    finally: check.close()
    return f"http://{ip}:{port}"


def team_groups(r):
    roster=roster_for(r) if r.discipline!="AE" else None
    membership={}
    for m in roster.members if roster else []:
        if m["slot"]=="替补": continue
        code=m["team"] if r.discipline=="AES" else m["athlete"]
        membership[code]=(m["team"],f'{m["owner"]} · {m["team"]} 队')
    grouped={}
    for row in entries(r).exclude(status="退赛").order_by("code"):
        key,label=membership.get(row.code,(row.unit,row.unit))
        grouped.setdefault(key,{"label":label,"rows":[]})["rows"].append(row)
    return grouped


def access_scope(r):
    return TeamDeclarationAccess.objects.filter(event_id=r.event_id,discipline=r.discipline,group=r.group)


def form_context(r,jump,group):
    decls={d.registration_id:d for d in Declaration.objects.filter(round=r,jump=jump)}
    attempts={a.registration_id:a for a in Attempt.objects.filter(round=r,jump=jump,registration__isnull=False)}
    rows=[]
    for row in group["rows"]:
        a=attempts.get(row.pk)
        d=decls.get(row.pk)
        obj=d or a
        category=(obj.dd_category if obj else "") or {"男":"M","女":"F"}.get(row.sex or group_sex(r),"")
        closed=bool(a and (a.start_snapshot or a.started_at or a.status not in ("就绪","收分中")))
        rows.append(dict(person=row,decl=d,values=obj,category=category,closed=closed))
    return dict(r=r,jump=jump,jumps=range(1,r.jumps+1),rows=rows,table=event_table(r.event),
                declaration_rounds=Round.objects.filter(event_id=r.event_id,group=r.group,discipline=r.discipline).order_by("pk"))


def jump_number(r,raw):
    try: jump=int(raw)
    except (TypeError,ValueError): raise Http404
    if not 1<=jump<=r.jumps: raise Http404
    return jump


def admin_context(r,query):
    groups=team_groups(r)
    team=query.get("team",next(iter(groups),""))
    if team not in groups: team=next(iter(groups),"")
    group=groups.get(team,{"rows":[],"label":""})
    jump=jump_number(r,query.get("jump",1))
    ctx=form_context(r,jump,group)
    access=access_scope(r).filter(team=team).first() if group["rows"] else None
    origin=portal_origin() if access else ""
    ctx.update(team=team,teams=[(k,v["label"]) for k,v in groups.items()],team_label=group["label"],
               share_url=f"{origin}/team-declare/{access.token}/" if access and origin else "",access=access,
               portal_available=bool(origin),admin_form=True,post_url=f"/round/{r.pk}/declarations/")
    return ctx


@staff_member_required
@require_POST
@transaction.atomic
def share(request,pk):
    if not request.user.is_superuser: return HttpResponse(status=403)
    r=get_object_or_404(Round,pk=pk)
    event=Event.objects.select_for_update().get(pk=r.event_id)
    team=request.POST.get("team","")
    if event.archived or team not in team_groups(r): raise Http404
    access=access_scope(r).filter(team=team).first()
    if request.POST.get("op")=="revoke":
        if access: access.delete()
    elif not access or request.POST.get("op")=="rotate":
        if not access:
            operator=get_user_model()(username="队伍申报-"+uuid.uuid4().hex,first_name=team[:100],is_active=False)
            operator.set_unusable_password()
            operator.save()
            access=TeamDeclarationAccess(event=event,discipline=r.discipline,group=r.group,team=team,operator=operator)
        access.token=uuid.uuid4()
        access.save()
    return redirect("/?"+urlencode(dict(page="starts",tab="declarations",round=pk,team=team,jump=jump_number(r,request.POST.get("jump",1)))))


@never_cache
@require_http_methods(["GET","POST"])
@transaction.atomic
def portal(request,token):
    scope=get_object_or_404(TeamDeclarationAccess,token=token)
    # Serialize writes against roster changes, DD edits and access revocation.
    if request.method=="POST":
        Event.objects.select_for_update().get(pk=scope.event_id)
        scope=get_object_or_404(TeamDeclarationAccess,pk=scope.pk,token=token)
    if scope.event.archived: raise Http404
    stages=Round.objects.filter(event=scope.event,discipline=scope.discipline,group=scope.group)
    stage_id=request.GET.get("round")
    if stage_id is not None and (not stage_id.isascii() or not stage_id.isdigit() or len(stage_id)>18): raise Http404
    r=get_object_or_404(stages,pk=stage_id) if stage_id else stages.order_by("pk").first()
    if not r: raise Http404
    group=team_groups(r).get(scope.team)
    if not group: raise Http404
    jump=jump_number(r,request.GET.get("jump",1))
    error=""
    status=200
    if request.method=="POST":
        data=request.POST
        row=next((row for row in group["rows"] if str(row.pk)==data.get("entry")),None)
        if row is None: raise Http404
        try:
            if data.get("table_revision")!=str(r.event.dd_revision) or not data.get("revision","").isdigit():
                raise Conflict("资料已更新，请刷新后重新申报。")
            category={"男":"M","女":"F"}.get(row.sex or group_sex(r)) or data.get("dd_category")
            code=data.get("code","").strip()
            if code not in event_table(r.event):
                kept=Declaration.objects.filter(round=r,jump=jump,registration=row,code=code,dd_manual=True).exists()
                if not kept: raise ValueError("请从本场动作库选择动作")
            if category not in ("M","F"): raise ValueError("请选择 DD 栏别")
            if r.discipline=="AES" and not data.get("right_ramp","").strip(): raise ValueError("请填写双人右侧台号")
            values=dict(code=code,ramp=data.get("ramp",""),right_ramp=data.get("right_ramp",""),dd_category=category,
                        revision=data["revision"],dd_mode="keep")
            with transaction.atomic(): save_declaration(row,r,jump,values,scope.operator)
            return redirect(request.path+"?"+urlencode(dict(round=r.pk,jump=jump,saved=row.pk)))
        except Conflict as exc: error,status=str(exc),409
        except ValueError as exc: error,status=str(exc),400
    ctx=form_context(r,jump,group)
    ctx.update(team_label=group["label"],post_url=request.path+"?"+urlencode(dict(round=r.pk,jump=jump)),
               error=error,saved=request.GET.get("saved",""))
    response=render(request,"competition/team_portal.html",ctx,status=status)
    response["Referrer-Policy"]="no-referrer"
    return response
