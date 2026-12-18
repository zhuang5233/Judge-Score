from django.contrib.admin.views.decorators import staff_member_required
from django.db import transaction,IntegrityError
from django.db.models import F,Max
from django.shortcuts import render,get_object_or_404,redirect
from django.http import HttpResponseBadRequest,HttpResponseForbidden, HttpResponse
import csv
import json
from urllib.parse import urlencode
from django.conf import settings
from django.views.decorators.http import require_POST
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.utils.cache import add_never_cache_headers
from .models import Attempt,Scorecard,Record,Round
from .rules import card,result
from .models import Bulletin,SeatReview
from .reports import ENTRY_NAME_HEADING,freeze
from .pairing import scoped_rounds
from .run_state import CLOSED

def role(user):
    if user.is_superuser: return "管理员"
    groups=list(user.groups.values_list("name",flat=True))
    allowed=[g for g in groups if g in ["裁判长","播报员"] or g in [f"J{i}" for i in range(1,8)]]
    return allowed[0] if len(allowed)==1 else ""

def recalculate(a,cards=None):
    if cards is None: cards=list(a.scorecard_set.order_by("seat").values_list("values",flat=True))
    a.formula_score=result(cards,a.dd,a.round.discipline,a.round.precision,a.round.method)
    a.score=a.formula_score if a.override_score is None else a.override_score

def public_updates(round_id):
    from django.db.models import Q
    signals=Q(note__startswith="比赛阶段")|Q(note__startswith="抽签排序")|Q(note__startswith="变更申报")|Q(note__startswith="activate ·")|Q(note__startswith="publish")|Q(note__startswith="重跳 ·")|Q(note__startswith="reopen ·")
    return Record.objects.filter(signals,attempt__round_id=round_id)

def seat_updates(records,job):
    from django.db.models import Q
    other_cards=Q(note__startswith="裁判提交 J")|Q(note__startswith="纸单补录 J")
    this_seat=Q(note__startswith=f"裁判提交 {job} ·")|Q(note__startswith=f"纸单补录 {job} ·")
    return records.filter(~other_cards|this_seat)

@staff_member_required
def desk(request):
    job=role(request.user)
    if not job: return HttpResponseForbidden()
    from .workspace import workspace_page, workspace_context
    page=workspace_page(request)
    rounds=scoped_rounds(request.user,Round.objects.select_related("event")).order_by("-event__date","id")
    selection=get_object_or_404(rounds,pk=request.GET["round"]) if request.GET.get("round") else rounds.filter(event__archived=False).first()
    if selection and job=="管理员" and page=="entries" and selection.event.meeting_id:
        from .directory import pool
        return pool(request,selection.event.meeting_id,origin=selection)
    if job=="管理员" and page=="desk" and not request.GET.get("round"):
        selection=rounds.filter(event__archived=False,event__meeting__live_round=F("pk")).first() or selection
    if selection and job!="管理员" and selection.event.meeting_id:
        live_id=selection.event.meeting.live_round
        if live_id:
            selection=get_object_or_404(rounds,pk=live_id,event__meeting_id=selection.event.meeting_id)
    if not selection and job!="管理员": return HttpResponse("该岗位尚无可用轮次")
    revisions=public_updates(selection.pk) if selection and job=="播报员" else Record.objects.filter(attempt__round=selection)
    if job.startswith("J"):
        revisions=seat_updates(revisions,job)
    cursor=revisions.aggregate(n=Max("pk"))["n"] or 0
    starts=Attempt.objects.filter(round=selection).order_by("jump","sequence")
    need_active = job!="管理员" or page in ("desk", "starts")
    active=starts.filter(status="收分中").first() if need_active else None
    if need_active and not active and selection and selection.phase in ("开始","完赛"):
        from .run_state import current_attempt
        active=current_attempt(selection)
    if selection and job!="管理员" and selection.phase=="准备" and not active:
        active=starts.filter(status__in=["就绪","成绩待定"]).first()
    from .teams import display_teams
    names=display_teams(selection)
    if active and active.team in names:active.unit=names[active.team]
    if job=="播报员":
        current_identity={field:getattr(active,field) for field in ("id","sequence","bib","name","unit","code","dd","ramp","right_ramp","jump")} if active else None
        published=Bulletin.objects.filter(round=selection).order_by("-version").first()
        starts=[dict(**row,status="已公布") for row in published.content["rows"]] if published else starts.filter(status="已公布")
        active=None
    cards=Scorecard.objects.filter(attempt=active).order_by("seat")
    seat=int(job[1:]) if job.startswith("J") else None
    if seat: cards=cards.filter(seat=seat)
    from .ranking import ranking,previous_scores
    need_ranking = job in ("裁判长","播报员") or (job=="管理员" and page=="rank")
    latest=Bulletin.objects.filter(round=selection).order_by("-version").first() if need_ranking else None
    standings=[]
    ranking_note=""
    if latest and not seat:
        try: standings=latest.content.get("standings") if "standings" in latest.content else ranking(latest.content["rows"],selection,previous_scores(selection))
        except ValueError as exc: ranking_note=str(exc)
    targets=Round.objects.filter(event=selection.event,group=selection.group,discipline=selection.discipline).exclude(pk=selection.pk) if selection else []
    if selection and selection.next_phase: targets=targets.filter(name=selection.next_phase)
    replay_url=""
    if selection:
        event_key="host-"+settings.REPLAY_NAMESPACE+"-"+str(selection.event_id)
        if job=="管理员" and page=="desk" and (not selection.event.meeting_id or selection.event.meeting.live_round==selection.pk or request.GET.get("replay")):
            requested=request.GET.get("replay")
            subject=get_object_or_404(Attempt.all_attempts,round=selection,pk=requested) if requested and requested.isdecimal() else (active or starts.exclude(status="就绪").order_by("-pk").first() or starts.first())
            if request.get_host().split(":")[0] in ("127.0.0.1","localhost"):
                params=dict(hostAttempt=1,history=int(bool(requested) and subject!=active),event=event_key,title=selection.event.title)
                if subject and requested and subject.legacy_media_event:
                    params["event"]="host-"+settings.REPLAY_NAMESPACE+"-"+str(subject.legacy_media_event)
                if subject:
                    target=subject.bib+" 号"+(f" · 成员 {subject.member}" if subject.member else "")
                    from django.db.models import Q
                    activated=Record.objects.filter(Q(note__startswith="activate ·")|Q(note__startswith="重跳 ·"),attempt=subject).order_by("-pk").first()
                    athlete = subject.name
                    if selection.discipline == "AES":
                        from .teams import roster_for
                        roster = roster_for(selection)
                        names = {m["slot"]: m["name"] for m in roster.members if m["team"] == subject.bib} if roster else {}
                        if names.get("左") and names.get("右"):
                            athlete = names["左"] + "、" + names["右"]
                    params["fileLabel"] = f"{subject.bib}号_{athlete}_{selection.group}_{selection.name}_第{subject.jump}跳"
                    params.update(activated=int(activated.created.timestamp()) if activated else "",attempt=str(subject.pk),target=target,label=f"{selection.group} · {selection.name} · 第{subject.jump}跳 · {target} {subject.name}")
                replay_url="http://127.0.0.1:8475/?"+urlencode(params)
        elif job=="裁判长" or seat:
            replay_url=f"/round/{selection.pk}/viewer/"
    if replay_url.startswith("/"):
        replay_url=getattr(request,"terminal_prefix","")+replay_url
    from .rules import seat_fields,ACTION_FIELDS,SYNC_FIELDS
    rejoin_url="/join/"
    if job!="管理员":
        from .models import Device
        from .terminal_keys import code_for
        device=Device.objects.filter(account=request.user).first()
        if device and device.entry_seed:
            rejoin_url=f"/{code_for(device.entry_seed)}"
    if selection and seat:
        fields=seat_fields(selection,seat)
        subject=""
        if active and selection.discipline=="AES" and fields==ACTION_FIELDS:
            side="左" if seat<=(selection.seats-3)//2 else "右"
            from .teams import roster_for
            roster=roster_for(selection) if selection.domestic_roster else None
            member=next((m for m in roster.members if m["team"]==active.bib and m["slot"]==side),None) if roster else None
            subject=side+"侧动作"+(f" · {member['bib']} {member['name']}" if member else "")
        elif fields==SYNC_FIELDS:
            subject="整对同步性"
        receipt=cards.first() if active else None
        from .assignments import seat_person
        assigned=seat_person(selection,job)
        seat_name=assigned.name if assigned else ("未选派" if selection.event.meeting_id else request.user.first_name)
        response=render(request,"competition/judge.html",dict(job=job,seat=seat,seat_name=seat_name,selection=selection,rounds=rounds,
            active=active,scoring_open=bool(active and active.status in ("收分中","已确认","已公布") and selection.phase in ("开始","完赛") and not selection.paused and seat<=selection.seats),cursor=cursor,replay_url=replay_url,subject=subject,fields=fields,enabled=seat<=selection.seats,
            receipt=receipt,rejoin_url=rejoin_url,card_before=json.dumps(receipt.values if receipt else None),
            score_fields=[(*field,receipt.values[i] if receipt else "") for i,field in enumerate(fields)]))
        add_never_cache_headers(response)
        return response
    if selection and job in ("裁判长","播报员"):
        context=dict(job=job,rounds=rounds,selection=selection,cursor=cursor,active=active,
                     standings=standings,ranking_note=ranking_note,replay_url=replay_url,rejoin_url=rejoin_url)
        if job=="裁判长":
            received={c.seat:c.values for c in cards}
            seats=range(1,selection.seats+1)
            labels=ACTION_FIELDS+SYNC_FIELDS if selection.discipline=="AES" else ACTION_FIELDS
            context["seats"]=seats
            context["seat_status"]=[(n,n in received) for n in seats]
            context["received"]=len(received)
            context["matrix"]=[]
            for field in labels:
                cells=[]
                for n in seats:
                    scale=seat_fields(selection,n)
                    cells.append("—" if field not in scale else received[n][scale.index(field)] if n in received else None)
                context["matrix"].append((field[0],cells))
            from decimal import Decimal
            marked=[]
            for label,cells in context["matrix"]:
                order=sorted(range(len(cells)),key=lambda i:(Decimal(cells[i]),i)) if selection.discipline!="AES" and len(received)==selection.seats else []
                marked.append((label,[(v,"low" if order and i==order[0] else "high" if order and i==order[-1] else "") for i,v in enumerate(cells)]))
            context["matrix"]=marked
            context["totals"]=[sum(map(Decimal,received[n])) if n in received else None for n in seats]
            if selection.discipline=="AES" and selection.seats==7 and selection.method=="middle" and len(received)==7:
                order=sorted(range(4), key=lambda idx:(context["totals"][idx],idx))
                context["cut_low"],context["cut_high"]=order[0]+1,order[-1]+1
            context["next_up"]=starts.filter(status="就绪").first()
            upcoming=context["next_up"]
            if upcoming and upcoming.team in names:upcoming.unit=names[upcoming.team]
            context["issues"]=SeatReview.objects.filter(attempt=active,closed_by__isnull=True)
        else:
            context["edition"]=latest
            published_units={}
            if latest:
                for row in latest.content["rows"]:
                    key=row["team"] if selection.discipline=="AET" else row["bib"]
                    units=published_units.setdefault(key,[])
                    if row["unit"] not in units: units.append(row["unit"])
            context["standings"]=[dict(row,unit=" ／ ".join(published_units[row["bib"]])) for row in standings]
            context["last"]=next((row for row in latest.content["rows"] if row.get("id")==latest.content.get("published_id")),None) if latest else None
            context["identity"]=current_identity
            context["current_identity"]=current_identity
            last=context["last"]
            if last:
                key=last["team"] if selection.discipline=="AET" else last["bib"]
                context["published_key"]=key
                context["last_rank"]=next((row["rank"] for row in standings if row["bib"]==key),None)
                context["published_cards"]=[(c["seat"],list(zip(seat_fields(selection,c["seat"]),c["values"]))) for c in last["cards"]]
            finished=[row["id"] for row in latest.content["rows"]] if latest else []
            context["upcoming"]=Attempt.objects.filter(round=selection).exclude(pk__in=finished).order_by("jump","sequence").values("id","sequence","bib","name","unit","code","dd","ramp","right_ramp","jump","team")
            if names:
                for row in context["upcoming"]:row["unit"]=names.get(row["team"],row["unit"])
        return render(request,"competition/monitor.html",context)
    from .ranking import eligible_for_advance
    eligible=eligible_for_advance(standings,selection) if selection and page=="rank" else [v for v in standings if v["rank"]]
    boundary=[];shortage=False
    if selection and selection.quota:
        count=selection.quota
        shortage=bool(eligible) and len(eligible)<count and selection.short_policy=="decision"
        if len(eligible)>count and selection.tie_policy=="hold" and eligible[count-1]["rank"]==eligible[count]["rank"]:
            boundary=[v for v in eligible if v["rank"]==eligible[count]["rank"]]
    if selection and (page=="desk" or (page=="starts" and request.GET.get("tab") not in ("dd","draw","order","preflight"))):
        past={a.pk:a for a in Attempt.all_attempts.filter(round=selection,status="重跳作废").prefetch_related("scorecard_set")}
        from .difficulty import entry_categories,entry_category
        categories=entry_categories(selection)
        for queued in starts:
            if queued.team in names:queued.unit=names[queued.team]
            queued.edit_category=entry_category(queued,categories)
            queued.previous_tries=[]
            previous=past.get(queued.replaces_id)
            while previous and previous not in queued.previous_tries:
                queued.previous_tries.append(previous)
                previous=past.get(previous.replaces_id)
    response=render(request,"competition/desk.html",dict(**workspace_context(request,page,selection,starts,active),boundary=boundary,shortage=shortage,start_version=(selection.startlist_set.aggregate(n=Max("version"))["n"] or 0) if selection and page=="starts" and request.GET.get("tab")=="draw" else 0,replay_url=replay_url,standings=standings,ranking_note=ranking_note,targets=targets,cursor=cursor,rounds=rounds,selection=selection,starts=starts,active=active,cards=cards,job=job,seat=seat, bulletins=Bulletin.objects.filter(round=selection).order_by("-version") if not seat else []))
    if page=="devices":
        response["Cache-Control"]="no-store, private"
        response["Referrer-Policy"]="same-origin"
    return response

@staff_member_required
@require_POST
def action(request,pk):
    job=role(request.user)
    op=request.POST.get("op")
    if op=="card" and request.POST.get("operator") and request.POST["operator"]!=str(request.user.pk):
        return HttpResponse("浏览器岗位已切换，请重新进入原评分席后提交",status=409)
    if job=="裁判长" and op!="flag" or job.startswith("J") and op!="card" or job in ("","播报员"): return HttpResponseForbidden()

    try:
        with transaction.atomic():
            from .models import Meeting
            if op in ("activate","reopen","publish_next","finish","publish","depart","rerun","card","confirm"):
                parent_id=Attempt.all_attempts.filter(pk=pk).values_list("round__event__meeting_id",flat=True).first()
                if parent_id:Meeting.objects.select_for_update().get(pk=parent_id)
            if op in ("edit","correct_declaration","activate","publish_next"):
                from .models import Event
                event_id=Attempt.all_attempts.filter(pk=pk).values_list("round__event_id",flat=True).first()
                get_object_or_404(Event.objects.select_for_update(),pk=event_id)
            round_id=Attempt.all_attempts.filter(pk=pk).values_list("round_id",flat=True).first()
            get_object_or_404(Round.objects.select_for_update(),pk=round_id)
            a=get_object_or_404(Attempt.all_attempts.select_for_update().select_related("round"),pk=pk)
            from .run_state import current_attempt
            current=current_attempt(a.round) if op=="card" and job.startswith("J") else None
            correction=bool(current and current.pk==a.pk and a.status in ("已确认","已公布"))
            withdraw_for_correction=False
            republish_correction=job=="管理员" and op in ("edit","correct_declaration","correct","correct_status") and a.status=="已公布"
            if op=="finish" and a.round.phase not in ("开始","完赛"):
                return HttpResponse("请先开始本轮",status=409)
            if a.round.phase!="开始" and (job!="管理员" or op in ("card","activate","depart","confirm","rerun","publish_next","DNS","DNF","DSQ","退赛","成绩待定")) and not (a.round.phase=="完赛" and (op=="card" and a.status!="收分中" or op=="publish_next" and job=="管理员")):
                return HttpResponse("本轮处于"+a.round.phase+"阶段，请由管理员开始比赛后操作",status=409)
            if not scoped_rounds(request.user,Round.objects.filter(pk=a.round_id)).exists(): return HttpResponseForbidden()
            if a.round.event.archived: return HttpResponse("请先在赛事库取消归档。",status=409)
            if (job!="管理员" or op in ("reopen","publish_next","rerun","depart","card","pause","resume")) and a.round.event.meeting_id and a.round.event.meeting.live_round!=a.round_id:
                return HttpResponse("现场轮次已切换，请刷新",status=409)
            if a.status in ("重跳作废","取消编排"): return HttpResponse("本跳已有重跳记录，请核对当前出场",status=409)
            op=request.POST["op"]
            expected=request.POST.get("revision")
            if expected is not None and int(expected)!=a.revision and op!="card": return HttpResponse("出场已更新，请刷新核对",status=409)
            if op in ("edit","correct_declaration") and job=="管理员":
                past=bool(a.started_at or a.start_snapshot or a.status not in ("就绪","收分中"))
                if past and op=="edit": return HttpResponse("本跳已出发或结束，请刷新后使用更正申报。",status=409)
                from django.core.exceptions import ValidationError
                from .difficulty import edited_dd,entry_category,entry_categories
                code=request.POST["code"].strip()
                ramp=request.POST["ramp"].strip()
                registered=entry_category(a,entry_categories(a.round))
                category=request.POST.get("dd_category") or registered
                if category not in ("","M","F"): raise ValueError("DD 栏别无效")
                dd=edited_dd(a,code,category,request.POST)
                old=f"{a.code}/{a.dd}/{a.ramp}/{a.right_ramp}"
                if a.round.discipline=="AES":a.right_ramp=request.POST.get("right_ramp",a.right_ramp).strip()
                mode=request.POST.get("dd_mode","keep")
                a.dd_manual=mode=="manual" or (mode=="keep" and a.dd_manual and code==a.code and (category==a.dd_category or not a.dd_category and not request.POST.get("dd_category")))
                a.code,a.dd,a.ramp,a.dd_category=code,dd,ramp,category
                try: a.full_clean()
                except ValidationError as exc: raise ValueError(str(exc)) from exc
                if a.registration_id and not past:
                    from .declarations import store_attempt
                    store_attempt(a,request.user)
                if a.score is not None:
                    recalculate(a)
                    a.status="已确认"
                op=f"变更申报 {old} → {code}/{a.dd}/{ramp}"
            elif op=="depart" and a.status=="收分中" and not a.start_snapshot:
                from django.utils import timezone
                if a.round.paused or not (a.code and a.dd and a.ramp): raise ValueError("请核对开赛状态和本跳申报")
                a.started_at=timezone.now()
                a.start_snapshot=dict(time=a.started_at.isoformat(),code=a.code,dd=str(a.dd),ramp=a.ramp,right_ramp=a.right_ramp,manual=a.dd_manual,category=a.dd_category,bib=a.bib,name=a.name)
                op="实际出发"
            elif op=="correct_start_time" and a.start_snapshot and job=="管理员":
                from django.utils import timezone
                from django.utils.dateparse import parse_datetime
                stamp=parse_datetime(request.POST.get("started_at",""))
                if not stamp:raise ValueError("请填写有效出发时间")
                if timezone.is_naive(stamp):stamp=timezone.make_aware(stamp)
                old=a.started_at
                a.started_at=stamp
                op=f"更正实际出发时间 {old} → {stamp}"
            elif op in ("score_override","score_restore") and a.score is not None:
                from .rules import number
                value=number(request.POST.get("value","")) if op=="score_override" else None
                if value is not None and (not 0<=value<1000000 or value.as_tuple().exponent < -2): raise ValueError("跳分须为非负数，最多两位小数")
                old=a.score
                a.override_score=value
                recalculate(a)
                a.status="已确认"
                op=f"管理员更正跳分 {old} → {a.score}"
            elif op=="pause" or op=="resume":
                subject=current_attempt(a.round) or Attempt.objects.filter(round=a.round,status__in=("就绪","成绩待定")).order_by("jump","sequence").first()
                if a.round.phase!="开始" or subject!=a:
                    return HttpResponse("当前出场已变更，请刷新后核对",status=409)
                a.round.paused=op=="pause"
                a.round.save(update_fields=["paused"])
            elif a.round.paused: raise ValueError("本轮已暂停")
            elif op in ("flag","resolve") and a.status=="收分中":
                reason=request.POST.get("reason","").strip()
                if op=="flag" and not reason: raise ValueError("请填写核查依据")
                if len(reason)>300: raise ValueError("核查备注最多 300 字")
                if op=="flag" and job=="裁判长":
                    n=int(request.POST["seat"])
                    if not 1<=n<=a.round.seats: raise ValueError("席位无效")
                    if SeatReview.objects.filter(attempt=a,seat=n,closed_by__isnull=True).exists(): raise ValueError("该席已有待处理核查")
                    SeatReview.objects.create(attempt=a,seat=n,reason=reason,opened_by=request.user)
                    op=f"裁判长标记核查 J{n}"
                elif op=="resolve" and job=="管理员":
                    issue=get_object_or_404(SeatReview,pk=request.POST["issue"],attempt=a,closed_by__isnull=True)
                    issue.closed_by=request.user
                    issue.resolution=reason
                    issue.save(update_fields=["closed_by","resolution"])
                    op=f"管理员处理核查 J{issue.seat}"
                else: return HttpResponseForbidden()
            elif op=="rerun" and a.status=="收分中":
                original=a
                original.status="重跳作废"
                original.revision+=1
                original.save(update_fields=["status","revision"])
                fields=("round_id","sequence","bib","name","jump","unit","team","member","code","dd_category","dd","ramp","right_ramp","registration_id","dd_manual")
                a=Attempt.objects.create(**{key:getattr(original,key) for key in fields},replaces=original,status="收分中")
                op=f"重跳 · 原跳 {original.pk} → 新跳 {a.pk}"
            elif op=="reopen" and a.status in ("DNS","DNF","DSQ","退赛","成绩待定"):
                a.status="收分中"
                a.outcome=""
                a.suspended_for_switch=False
                if a.round.phase=="完赛":
                    a.round.phase="开始"
                    a.round.save(update_fields=["phase"])
                    Record.objects.create(attempt=a,operator=request.user,note="比赛阶段 · 开始 · 恢复收分")
            elif op=="field_note" and job=="管理员":
                op="现场记录"
            elif op=="activate" and a.status in ("就绪","成绩待定","收分中"):
                prior=current_attempt(a.round)
                if prior and prior.pk==a.pk:
                    prior=None
                if prior:
                    prior=get_object_or_404(Attempt.objects.select_for_update(),pk=prior.pk)
                    if prior.status!="收分中" or prior.start_snapshot or Scorecard.objects.filter(attempt=prior).exists():
                        from .run_state import publish_current
                        publish_current(prior,request.user)
                    else:
                        prior.status="就绪"
                        prior.revision+=1
                        prior.save(update_fields=["status","revision"])

                from .teams import check_round
                check_round(a.round,lock=True)
                if a.round.event.meeting_id and a.round.event.meeting.live_round!=a.round_id:
                    raise ValueError("请先切换现场至本轮")
                a.status="收分中"
                a.suspended_for_switch=False
            elif op in ("publish","publish_next","finish") and a.status in ("收分中",*CLOSED):
                from .run_state import publish_current
                pending=Attempt.objects.filter(round=a.round).exclude(pk=a.pk).exclude(status__in=CLOSED)
                if op=="finish" and pending.exists():
                    raise ValueError("本轮仍有待赛选手，请选择下一位")
                if op=="publish_next" and pending.exists() and not pending.filter(status="就绪").exists():
                    raise ValueError("请从出场队列选择需要继续比赛的选手")
                selected=current_attempt(a.round)
                if op=="publish" and pending.exists() and selected and selected.pk==a.pk:
                    return HttpResponse("请选择下一位时公布当前成绩",status=409)
                publish_current(a,request.user)
                if op=="finish" or not pending.exists():
                    op="finish"
            elif op=="withdraw" and job=="管理员" and a.status=="已公布":
                a.status="已确认" if a.outcome in ("","已确认") else a.outcome
                a.outcome=""
                op="publish_withdraw"
            elif op=="correct_status" and job=="管理员" and a.status in ("已公布","已确认"):
                old=a.outcome or a.status
                status=request.POST.get("outcome")
                if status=="正常完赛":
                    cards=list(Scorecard.objects.filter(attempt=a).order_by("seat").values_list("values",flat=True))
                    if len(cards)!=a.round.seats: raise ValueError("恢复正常完赛须先核对全部分卡")
                    recalculate(a,cards)
                    a.status="已确认"
                elif status in ("DNS","DNF","DSQ","退赛"):
                    a.score=None
                    a.status=status
                else: raise ValueError("比赛状态无效")
                a.outcome=a.status if republish_correction else ""
                op=f"管理员更正状态 {old} → {status}"
            elif op=="correct" and job=="管理员" and a.status in ("收分中","已确认","已公布"):
                if a.outcome in ("DNS","DNF","DSQ","退赛"):
                    return HttpResponse("请先恢复正常完赛再修改分卡",status=409)
                seat=int(request.POST["seat"])
                saved=get_object_or_404(Scorecard,attempt=a,seat=seat)
                if str(saved.values)!=request.POST["before"]:
                    return HttpResponse("分卡已修订，请刷新核对",status=409)
                raw=request.POST.getlist("part") if "part" in request.POST else request.POST["values"].split()
                vals=card(raw,a.round.discipline=="AES" and seat>a.round.seats-3)
                old=saved.values
                saved.values=list(map(str,vals))
                saved.save(update_fields=["values"])
                all_cards=list(Scorecard.objects.filter(attempt=a).order_by("seat").values_list("values",flat=True))
                if a.status!="收分中":
                    recalculate(a,all_cards)
                    a.status="已确认"
                op=f"管理员更正 J{seat} {old} → {saved.values}"
            elif op=="card" and job.startswith("J") and a.status!="收分中" and not correction:
                i=int(request.POST["seat"])
                if i!=int(job[1:]): return HttpResponseForbidden()
                saved=Scorecard.objects.filter(attempt=a,seat=i,operator=request.user).first()
                raw=request.POST.getlist("part") if "part" in request.POST else request.POST["values"].split()
                vals=card(raw,a.round.discipline=="AES" and i>a.round.seats-3)
                if saved and card(saved.values,a.round.discipline=="AES" and i>a.round.seats-3)==vals:
                    return redirect(f"/?round={a.round_id}")
                return HttpResponse("本跳已关闭，请核对本席收分记录",status=409)
            elif a.status!="收分中" and not correction:
                raise ValueError("该出场当前未开放收分")
            elif op=="card":
                i=int(request.POST["seat"])
                if job.startswith("J") and i!=int(job[1:]): return HttpResponseForbidden()
                if not 1<=i<=a.round.seats: raise ValueError("席位无效")
                raw=request.POST.getlist("part") if "part" in request.POST else request.POST["values"].split()
                vals=card(raw,a.round.discipline=="AES" and i>a.round.seats-3)
                values=list(map(str,vals))
                previous=Scorecard.objects.filter(attempt=a,seat=i).first()
                if previous and job.startswith("J") and previous.operator_id==request.user.pk and card(previous.values,a.round.discipline=="AES" and i>a.round.seats-3)==vals:
                    return redirect(f"/?round={a.round_id}")
                if job.startswith("J") and "card_before" in request.POST:
                    expected=json.loads(request.POST["card_before"])
                    if expected!=(previous.values if previous else None):
                        return HttpResponse("本席分值已更新，请刷新核对后再提交",status=409)
                if previous and job.startswith("J"):
                    old=previous.values
                    previous.values=values
                    previous.operator=request.user
                    previous.save(update_fields=["values","operator"])
                    op=f"裁判提交 J{i} · 修订 {old} → {values}"
                else:
                    Scorecard.objects.create(attempt=a,seat=i,values=values,operator=request.user)
                    op=f"纸单补录 J{i}" if job=="管理员" else f"裁判提交 J{i}"
                if correction:
                    withdraw_for_correction=a.status=="已公布"
                    a.status="收分中"
                    a.score=None
                    a.outcome=""
                    if a.round.phase=="完赛":
                        a.round.phase="开始"
                        a.round.save(update_fields=["phase"])
                        Record.objects.create(attempt=a,operator=request.user,note="比赛阶段 · 开始 · 当前选手改分，待重新确认")
                if not a.start_snapshot:
                    from django.utils import timezone
                    a.start_snapshot=dict(time=timezone.now().isoformat(),source="first_card",code=a.code,dd=str(a.dd),ramp=a.ramp,right_ramp=a.right_ramp,manual=a.dd_manual,category=a.dd_category,bib=a.bib,name=a.name)
            elif op=="confirm":
                if SeatReview.objects.filter(attempt=a,closed_by__isnull=True).exists(): raise ValueError("尚有分卡待管理员核查")
                cards=list(Scorecard.objects.filter(attempt=a).order_by("seat").values_list("values",flat=True))
                if len(cards)!=a.round.seats: raise ValueError("分卡未收齐")
                recalculate(a,cards)
                a.status="已确认"
            elif op in ("DNS","DNF","DSQ","退赛","成绩待定"): a.status=op
            else: raise ValueError("无效操作")
            reason=request.POST.get("reason","").strip()
            if request.POST.get("op")=="edit": reason=""
            elif not reason and job!="管理员": raise ValueError("请填写操作依据")
            if republish_correction:a.status="已公布"
            a.revision+=1
            a.save()
            if republish_correction:
                freeze(a,request.user)
                Record.objects.create(attempt=a,operator=request.user,note="publish · 管理员更正已公布成绩")
            if withdraw_for_correction:
                freeze(a,request.user,withdrawn=True)
                Record.objects.create(attempt=a,operator=request.user,note="publish_withdraw · 当前选手裁判改分，待重新确认公布")
            if op=="publish_withdraw":freeze(a,request.user,withdrawn=True)
            if op=="publish_next":
                following=Attempt.objects.select_for_update().filter(round=a.round,status="就绪").order_by("jump","sequence").first()
                if following:
                    from .teams import check_round
                    check_round(a.round,lock=True)
                    following.status="收分中"
                    following.revision+=1
                    following.save(update_fields=["status","revision"])
                    Record.objects.create(attempt=following,operator=request.user,note="activate · 公布上一跳后激活"+(f" · {reason}" if reason else ""))
            from .run_state import finish_if_complete
            previous_phase=a.round.phase
            finish_if_complete(a.round)
            if previous_phase!=a.round.phase:
                Record.objects.create(attempt=a,operator=request.user,note="比赛阶段 · "+a.round.phase)
            Record.objects.create(attempt=a,operator=request.user,note=f"{op} · {reason or a.status}")
    except (ValueError,KeyError,IntegrityError) as exc:
        return HttpResponseBadRequest("操作未保存：" + ("已有活动出场或该席已提交" if isinstance(exc,IntegrityError) else str(exc)))
    return redirect(f"/?round={a.round_id}")

@staff_member_required
def results_csv(request,pk):
    if role(request.user) not in ("管理员","播报员","裁判长"): return HttpResponseForbidden()
    r=get_object_or_404(scoped_rounds(request.user,Round.objects.all()),pk=pk)
    latest=Bulletin.objects.filter(round=r).order_by("-version").first()
    if latest:
        from .reports import bulletin
        return bulletin(request,latest.pk,"csv")
    response=HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"]='attachment; filename="published-jumps.csv"'
    response.write("\ufeff")
    writer=csv.writer(response)
    writer.writerow(["赛事","组别","轮次","顺序","号码",ENTRY_NAME_HEADING[r.discipline],"动作","DD","跳次","状态","跳分"])
    for a in Attempt.objects.filter(round=r,status="已公布").order_by("jump","sequence"):
        row=[r.event.title,r.group,r.name,a.sequence,a.bib,a.name,a.code,a.dd,a.jump,a.outcome,a.score]
        writer.writerow(["'"+v if isinstance(v,str) and v.startswith(("=","+","-","@")) else v for v in row])
    return response


@staff_member_required
@xframe_options_sameorigin
def viewer(request,pk):
    job=role(request.user)
    if job!="裁判长" and not job.startswith("J"):return HttpResponseForbidden()
    r=get_object_or_404(scoped_rounds(request.user,Round.objects.select_related("event__meeting")),pk=pk)
    embedded=request.GET.get("embedded")=="1"
    prefix=getattr(request,"terminal_prefix","")
    if r.event.meeting_id and r.event.meeting.live_round and r.event.meeting.live_round!=pk:
        return redirect(f"{prefix}/round/{r.event.meeting.live_round}/viewer/"+("?embedded=1" if embedded else ""))
    base="http://127.0.0.1:8475/" if request.get_host().split(":")[0] in ("127.0.0.1","localhost") else "/replay-view/"
    if base.startswith("/"):
        base=getattr(request,"terminal_prefix","")+base
    url=base+"?"+urlencode(dict(replayView=f"host-{settings.REPLAY_NAMESPACE}-{r.event_id}"))
    response=render(request,"competition/viewer.html",dict(r=r,url=url,embedded=embedded,return_url=f"{prefix}/?round={r.pk}",return_label="返回评分" if job.startswith("J") else "返回裁判长"))
    add_never_cache_headers(response)
    return response
