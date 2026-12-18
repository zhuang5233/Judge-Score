from django.shortcuts import render
from django.core import signing
from django.contrib.admin.views.decorators import staff_member_required
from django.db import models, transaction
from django.http import HttpResponse, HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect
from django.template.loader import render_to_string
from django.views.decorators.http import require_POST
from .models import Attempt, Event, Round, StartList
from .pairing import scoped_rounds
from django.utils import timezone

@staff_member_required
@require_POST
def issue_startlist(request,pk):
    if not request.user.is_superuser:
        return HttpResponseForbidden()
    with transaction.atomic():
        event_id=get_object_or_404(Round.objects.only("event_id"),pk=pk).event_id
        Event.objects.select_for_update().get(pk=event_id)
        r=get_object_or_404(Round.objects.select_for_update(),pk=pk)
        from .report_center import start_attempts
        if not start_attempts(r).exists():
            return HttpResponseBadRequest("尚未抽签或生成晋级顺序")
        starts=Attempt.objects.filter(round=r).order_by("jump","sequence")
        if not starts.exists() or not r.event.meeting_id and starts.exclude(status="就绪").exists():
            return HttpResponseBadRequest("须在本轮开赛前核对完整出场名单")
        from .teams import check_round
        try: members=check_round(r,lock=True)
        except ValueError as exc: return HttpResponseBadRequest(str(exc))
        rows=list(starts.values("jump","sequence","bib","unit","name","code","dd","ramp","right_ramp","team","member"))
        names={m["team"]:m["team_name"] for m in members if m.get("team_name")}
        for row in rows:
            if row["team"] in names:row["unit"]=names[row["team"]]
            row["dd"]=str(row["dd"]) if row["dd"] is not None else "待申报"
            if row.get("right_ramp"):row["ramp"]+=" ／ "+row["right_ramp"]
        data=dict(event=r.event.title,venue=r.event.venue,date=r.event.date_range,start_time=timezone.localtime(r.start_time).strftime("%Y-%m-%d %H:%M") if r.start_time else "",phase=r.name,group=r.group,basis=r.basis,rows=rows,members=members)
        data["members"]=[{k:v for k,v in m.items() if k!="athlete"} for m in data["members"]]
        previous=StartList.objects.filter(round=r).order_by("-version").first()
        if previous and previous.content==data:
            edition=previous
        else:
            edition=StartList.objects.create(round=r,issuer=request.user,version=previous.version+1 if previous else 1,content=data)
    return redirect(f"/startlist/{edition.pk}.html")

@staff_member_required
def startlist(request,pk,fmt):
    edition=get_object_or_404(StartList,pk=pk,round__in=scoped_rounds(request.user,Round.objects.all()))
    html=render_to_string("competition/startlist.html",dict(d=edition.content,edition=edition))
    if fmt=="html":
        return HttpResponse(html)
    if fmt=="pdf":
        from weasyprint import HTML
        from .pdf_fonts import embed_cid_fonts
        return HttpResponse(HTML(string=html).write_pdf(finisher=embed_cid_fonts),content_type="application/pdf")
    return HttpResponseBadRequest("格式无效")

def draw_block(r):
    sources=Round.objects.filter(event_id=r.event_id,group=r.group,discipline=r.discipline).filter(
        models.Q(next_phase=r.name)|models.Q(repechage=r.name))
    if sources.exists():
        if not r.qualifications.exists(): return "本轮等待晋级名单。"
        if sources.exclude(start_order="draw").exists(): return "本轮按已设晋级顺序编排。"
    if not sources.exists() and r.event.meeting_id and r.discipline in ("AET","AES"):
        from .teams import roster_for
        roster=roster_for(r)
        if roster and roster.members:
            if r.phase!="准备" or Attempt.objects.filter(round=r).exclude(status="就绪").exists():
                return "本轮已经开始，已生效签序可在下方查看。"
            return ""
    if not sources.exists():
        from .registration import entries
        missing=entries(r).exclude(status="退赛").filter(bib="").count()
        if missing: return f"本小项还有 {missing} 名参赛者缺少号码布，请在运动员管理中编排。"
    if not Attempt.objects.filter(round=r).exists(): return "请先在运动员管理中编排本小项号码布。"
    if Attempt.objects.filter(round=r).exclude(status="就绪").exists(): return "本轮已经开始，已生效签序可在下方查看。"
    return ""


@staff_member_required
@require_POST
def draw(request,pk):
    """Draw each competing unit once; apply the order to every scheduled jump."""
    from collections import defaultdict
    from secrets import SystemRandom
    from .teams import check_round
    if not request.user.is_superuser: return HttpResponseForbidden()
    basis=request.POST.get("basis","").strip()
    if len(basis)>300: return HttpResponseBadRequest("抽签备注最多 300 字")
    with transaction.atomic():
        event_id=get_object_or_404(Round.objects.only("event_id"),pk=pk).event_id
        Event.objects.select_for_update().get(pk=event_id)
        r=get_object_or_404(Round.objects.select_for_update(),pk=pk)
        blocked=draw_block(r)
        if blocked: return HttpResponseBadRequest(blocked)
        starts=list(Attempt.objects.select_for_update().filter(round=r).order_by("jump","sequence"))
        from .teams import roster_for
        from .assignments import by_team,save_numbered_teams
        roster=roster_for(r) if r.event.meeting_id and r.discipline in ("AET","AES") and not r.qualifications.exists() else None
        teams=by_team(roster.members) if roster else {}
        if (not starts and not teams) or any(a.status!="就绪" for a in starts):
            return HttpResponseBadRequest("抽签须在开赛前进行")
        old=StartList.objects.filter(round=r).order_by("-version").first()
        token=request.POST.get("ticket","")
        if token and old and old.content.get("draw",{}).get("ticket")==token: return redirect(f"/startlist/{old.pk}.html")
        if request.POST.get("version")!=str(old.version if old else 0):
            transaction.set_rollback(True)
            return HttpResponse("出发单已更新，请刷新核对",status=409)
        groups=defaultdict(list)
        for a in starts: groups[a.team if r.discipline=="AET" else a.bib].append(a)
        candidates=list(teams if teams else groups)
        order=candidates.copy()
        state=[r.pk,old.version if old else 0,[[a.pk,a.revision,a.bib,a.team,a.member,a.sequence] for a in starts]]
        if teams:state.append(roster.version)
        if token:
            try: receipt=signing.loads(token,salt="start-draw",max_age=3600)
            except signing.BadSignature:return HttpResponseBadRequest("抽签预览已失效")
            if receipt["state"]!=state:return HttpResponse("名单已变更，请重新预览",status=409)
            entered=receipt["order"]
        else:entered=request.POST.get("ordered","").split()
        if entered:
            if len(entered)!=len(candidates) or set(entered)!=set(candidates): return HttpResponseBadRequest("现场签序须包含全部参赛号码或队号，每项仅一次")
            order=entered
        else: SystemRandom().shuffle(order)
        if request.POST.get("preview"):
            token=signing.dumps(dict(state=state,order=order),salt="start-draw",compress=True)
            return render(request,"competition/draw_preview.html",dict(r=r,order=order,version=state[1],ticket=token,basis=basis))
        try:
            if teams:
                numbers={team:str(i) for i,team in enumerate(order,1)}
                save_numbered_teams(r,roster,teams,numbers,request.user)
                starts=list(Attempt.objects.select_for_update().filter(round=r).order_by("jump","sequence"))
                groups.clear()
                for a in starts:groups[a.team if r.discipline=="AET" else a.bib].append(a)
                if set(groups)!=set(numbers.values()) or any(a.status!="就绪" for a in starts):
                    raise ValueError("出场队伍与报名名单不一致，请核对")
            members=check_round(r,lock=True)
        except ValueError as exc:
            transaction.set_rollback(True)
            return HttpResponseBadRequest(str(exc))
        # Move out of both old and target ranges before assigning final positions.
        offset=max(max(a.sequence for a in starts),len(starts))+1
        if offset*2>2147483647:
            transaction.set_rollback(True)
            return HttpResponseBadRequest("当前顺序号过大，须先核对编排")
        from django.db.models import F
        Attempt.objects.filter(round=r).update(sequence=F("sequence")+offset)
        positions=defaultdict(int)
        for team in order:
            for a in sorted(groups[numbers[team] if teams else team],key=lambda a:(a.jump,a.member or 0)):
                positions[a.jump]+=1
                a.sequence=positions[a.jump]
                a.revision+=1
        Attempt.objects.bulk_update(starts,["sequence","revision"])
        rows=list(Attempt.objects.filter(round=r).order_by("jump","sequence").values("jump","sequence","bib","unit","name","code","dd","ramp","right_ramp","team","member"))
        names={m["team"]:m["team_name"] for m in members if m.get("team_name")}
        for row in rows:
            if row["team"] in names:row["unit"]=names[row["team"]]
            row["dd"]=str(row["dd"]) if row["dd"] is not None else "待申报"
            if row.get("right_ramp"):row["ramp"]+=" ／ "+row["right_ramp"]
        data=dict(event=r.event.title,venue=r.event.venue,date=r.event.date_range,start_time=timezone.localtime(r.start_time).strftime("%Y-%m-%d %H:%M") if r.start_time else "",phase=r.name,group=r.group,basis=r.basis,rows=rows,
                  members=[{k:v for k,v in m.items() if k!="athlete"} for m in members],
                  draw=dict(basis=basis,candidates=candidates,order=order,ticket=token))
        edition=StartList.objects.create(round=r,issuer=request.user,version=old.version+1 if old else 1,content=data)
        from .models import Record
        Record.objects.create(attempt=starts[0],operator=request.user,note=f"抽签排序 · 出发单 v{edition.version}")
    if request.POST.get("one_click"):
        return redirect(f"/?page=starts&tab=draw&round={pk}")
    return redirect(f"/startlist/{edition.pk}.html")
