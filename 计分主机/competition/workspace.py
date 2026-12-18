from decimal import Decimal
from django.db.models import Q
from django.http import Http404
from .models import Event,Record,Device,Attempt,Round
from .report_center import REPORT_PAGES

PRINT_NAV=[*((key,label,"Printer") for key,(label,_) in REPORT_PAGES.items()),
           ("certificates","证书打印","Printer"),("print-books","汇编成绩册","Table")]

NAV=[
    ("现场",[("desk","控制台","SlidersHorizontal")]),
    ("赛事",[("library","赛事库","ClockCounterClockwise"),("rules","比赛设置","FlagBanner")]),
    ("编排",[("entries","运动员库","UsersThree"),("starts","动作出场","Path")]),
    ("排名晋级",[("rank","排名晋级","Table")]),
    ("打印",PRINT_NAV),
    ("保障",[("devices","设备链接","Plugs"),("network","网络部署","Path"),("audit","操作记录","ClipboardText")]),
]

def meeting_round(meeting):
    if not meeting.pk:
        return None
    rounds=Round.objects.select_related("event").filter(event__meeting=meeting,event__archived=False)
    if meeting.live_round:
        return rounds.filter(pk=meeting.live_round).first() or rounds.first()
    return rounds.first()

def workspace_page(request):
    page=request.GET.get("page","desk")
    if page not in {key for group,items in NAV for key,_,icon in items}: page="desk"
    return page

def workspace_context(request,page,selection,starts,active):
    ctx=dict(page=page,nav=NAV,controls=[("DNS","DNS"),("DNF","DNF"),("DSQ","DSQ")])
    if selection and page!="library":
        ctx["project_rounds"]=list(selection.event.round_set.all())
        ctx["projects"]=list(dict.fromkeys((r.discipline,r.get_discipline_display()) for r in ctx["project_rounds"]))
    if selection and (page in REPORT_PAGES or page=="certificates"):
        from .report_center import print_group
        labels={}
        for stage in ctx["project_rounds"]:
            key=(stage.discipline,stage.group)
            if key not in labels: labels[key]=print_group(stage)
            stage.print_label=labels[key]
    if selection and page in ("desk","starts"):
        from .difficulty import event_table
        ctx["edit_dd_table"]=event_table(selection.event)
    if selection and page=="starts":
        tab=request.GET.get("tab","declarations")
        ctx.update(start_tab=tab,start_tabs=[("declarations","动作申报"),("online","公网申报"),("draw","抽签"),("order","出发顺序"),("dd","DD 动作库"),("preflight","开赛检查")])
        if tab=="declarations" or tab not in ("online","dd","draw","order","preflight"):
            from .team_declarations import admin_context
            ctx.update(admin_context(selection,request.GET))
        if tab=="online":
            from .online_entries import context
            ctx.update(context(selection))
        if tab=="draw":
            from .startlists import draw_block
            latest=selection.startlist_set.filter(content__has_key="draw").order_by("-version").first()
            ctx.update(draw_block=draw_block(selection),draw_result=latest)
        if tab=="order":
            from .report_center import start_table
            table=start_table(selection)
            ctx.update(start_athletes=table["start_athletes"],multi_round=table["multi_round"])
        if tab=="dd":
            code=request.GET.get("code","").strip()
            ctx.update(code=code,dd_rows=[(key,row) for key,row in sorted(ctx["edit_dd_table"].items()) if code.lower() in key.lower()])
        if tab=="preflight":
            from .preflight import checklist
            ctx["check"]=checklist(selection)
    if selection and page=="print-books":
        from .printing import print_events
        event=selection.event
        scope=print_events(request.user).filter(meeting_id=event.meeting_id) if event.meeting_id else Event.objects.none()
        from .meetings import book_projects
        ctx["print_books"]=book_projects(scope)
    if page=="certificates" and selection:
        from .certificates import context
        ctx.update(context(request,selection))
    if page in REPORT_PAGES and selection:
        from .report_center import catalog, roster_catalog
        label,kinds=REPORT_PAGES[page]
        items=roster_catalog(selection,kinds[0]) if kinds[0] in ("bib","confirm") else [
            item for item in catalog(selection) if item["kind"] in kinds]
        available=[item for item in items if item["available"]]
        preferred=next((item for item in available if item["key"]==f"results:{selection.pk}"),None)
        if not preferred:
            preferred=next((item for item in available if item["round"].pk==selection.pk),None)
        if not preferred and page!="start-orders":
            preferred=next((item for item in available if item["round"].group==selection.group),None)
        history=(book for book in selection.event.reportbook_set.defer("payload").order_by("-version")
                 if any(doc["kind"] in kinds for doc in book.manifest.get("documents",[])))
        from itertools import islice
        ctx.update(report_catalog=items,report_label=label,report_default=preferred["key"] if preferred else "",
                   report_history=list(islice(history,30)))
    if selection and (page=="rank" or page=="desk" and selection.phase=="完赛"):
        from .ranking import needs_publication
        ctx["pending_publication"]=needs_publication(selection,[a for a in starts if a.status!="已公布"])
    if page=="desk" and selection:
        ctx["round_is_live"]=not selection.event.meeting_id or selection.event.meeting.live_round==selection.pk
        inspect=request.GET.get("inspect")
        selected_id=inspect or (str(active.pk) if active else None)
        target=next((a for a in starts if str(a.pk)==selected_id),None) if selected_id else next(iter(starts),None)
        if inspect and target is None: raise Http404("本轮没有该出场记录")
        ctx["control_attempt"]=target
        from .rules import ACTION_FIELDS,SYNC_FIELDS,seat_fields
        headers=ACTION_FIELDS+SYNC_FIELDS if selection.discipline=="AES" else ACTION_FIELDS
        ctx["score_headers"]=[field[0] for field in headers]
        saved={c.seat:c for c in target.scorecard_set.all()} if target else {}
        ctx["desk_received"]=len(saved)
        exception=target and target.status=="已公布" and target.outcome in ("DNS","DNF","DSQ","退赛")
        if exception:
            ctx["published_exception"]=target.outcome
            if len(saved)==selection.seats:
                ctx["controls"].append(("正常完赛","恢复正常完赛"))
        ctx["score_rows"]=[]
        for n in range(1,selection.seats+1):
            scale=seat_fields(selection,n)
            receipt=saved.get(n)
            cells=[dict(label=field[0],limit=field[1],step=field[2],applies=field in scale,
                        value=receipt.values[scale.index(field)] if receipt and field in scale else None) for field in headers]
            editable=bool(target and not exception and not selection.paused and (receipt and target.status in ("收分中","已确认","已公布") or target.status=="收分中" and selection.phase=="开始"))
            ctx["score_rows"].append(dict(seat=n,cells=cells,total=sum(map(Decimal,receipt.values)) if receipt else None,
                                          receipt=receipt,editable=editable))
        ctx["score_groups"]=[dict(label="",headers=ctx["score_headers"],rows=ctx["score_rows"])]
        if selection.discipline=="AES":
            ctx["score_groups"]=[dict(label=label,headers=[field[0] for field in fields],
                rows=[dict(row,cells=[cell for cell in row["cells"] if cell["applies"]]) for row in ctx["score_rows"] if (row["seat"]>selection.seats-3)==sync])
                for label,fields,sync in (("动作分",ACTION_FIELDS,False),("同步分",SYNC_FIELDS,True))]
        ctx["next_up"]=Attempt.objects.filter(round=selection,status__in=("就绪","成绩待定")).order_by("jump","sequence").first()
    if page=="library" or not selection:
        search=request.GET.get("q","").strip()
        archive_filter=request.GET.get("state","")
        candidates=Event.objects.all()
        if archive_filter in ("open","archived"):
            candidates=candidates.filter(archived=archive_filter=="archived")
        date=request.GET.get("date","")
        if date:
            from django.core.exceptions import ValidationError
            try: candidates=candidates.filter(Q(date__lte=date,end_date__gte=date)|Q(date=date,end_date__isnull=True))
            except ValidationError: candidates=candidates.none()
        from .models import Meeting
        events=list(candidates.filter(Q(title__icontains=search)|Q(venue__icontains=search)|Q(season__icontains=search)|Q(meeting__title__icontains=search)).order_by("-date","pk").select_related("meeting").prefetch_related("round_set"))
        grouped={}
        first_rounds={}
        for event in events:
            stages=list(event.round_set.all())
            live=event.meeting.live_round if event.meeting_id else None
            event.entry_round=min(stages,key=lambda r:(r.pk!=live,r.pk),default=None)
            event.kind_label={"AE":"个人","AET":"混合团体","AES":"双人同步"}.get(event.kind,"")
            if event.meeting_id:
                grouped.setdefault(event.meeting_id,[]).append(event)
                if not event.archived and event.entry_round:
                    first_rounds.setdefault(event.meeting_id,event.entry_round.pk)
        meetings=Meeting.objects.filter(Q(pk__in=grouped)|Q(title__icontains=search)).order_by("-pk")
        ctx["library_groups"]=[dict(meeting=m,roster_round=first_rounds.get(m.pk),events=grouped.get(m.pk,[])) for m in meetings if m.pk in grouped or not archive_filter and not date]
        ctx.update(archive_filter=archive_filter,date=date,events=[e for e in events if not e.meeting_id],search=search)
    if selection and page=="entries":
        if selection.event.meeting_id and request.GET.get("view")!="group":
            from .meeting_athletes import context
            ctx.update(context(selection,request.GET))
            return ctx
        from .registration import entries, roster_for_edit, team_units, member_key
        query=request.GET.get("q","").strip()
        options={}
        for stage in ctx["project_rounds"]:
            options.setdefault((stage.discipline,stage.group),stage)
        team=selection.discipline!="AE"
        registry=entries(selection)
        members=[]
        if team:
            roster=roster_for_edit(selection)
            for m in roster.members:
                if not query or any(query.casefold() in str(value).casefold() for value in (m["name"],m["unit"],m["bib"])):
                    members.append(dict(m,idx=member_key(selection,m["athlete"])))
            registry=registry.exclude(code__in=team_units(roster.members,selection))
            ctx["roster_version"]=roster.version
        registry=registry.filter(Q(name__icontains=query)|Q(bib__icontains=query)|Q(unit__icontains=query)).order_by("unit","name","pk")
        ctx.update(registry=registry,members=members,team=team,athlete_scopes=options.values(),query=query)
    if selection and page=="audit":
        from .models import DeclarationChange
        ctx["declaration_history"]=DeclarationChange.objects.filter(declaration__round__event=selection.event).select_related("operator","declaration__registration","declaration__round").order_by("-pk")
        ctx["records"]=Record.objects.filter(attempt__round__event=selection.event).select_related("attempt__round","operator").order_by("-created")
    if selection and page=="network":
        from .models import CloudConnection,PublicFeed,HostNetwork
        from .cloud_publish import scope,status,audience_url
        from .network_settings import interfaces
        from .team_network import lan_address
        config=CloudConnection.objects.filter(pk=1).first()
        feed=PublicFeed.objects.filter(**scope(selection.event)).first()
        network=HostNetwork.objects.filter(pk=1).first()
        choices=interfaces()
        ctx.update(cloud=config,public_feed=feed,public_status=status(feed,config),network_choices=choices,
                   network_address=network.address if network else None,current_address=lan_address(),
                   network_missing=bool(network and network.address and network.address not in {row["address"] for row in choices}),
                   public_url=audience_url(config,feed))
    if selection and page=="devices":
        from .pairing import positions, terminal_rows
        from .models import Official
        from .team_declarations import portal_origin
        scope=Device.objects.filter(event__meeting_id=selection.event.meeting_id) if selection.event.meeting_id else Device.objects.filter(event=selection.event)
        scope=scope.filter(Q(event=selection.event)|Q(account__is_active=True))
        from .assignments import panel_rows
        people=panel_rows(selection)
        panel={p.pk for p in people}
        assigned={p.position:p.name for p in people}
        if not people:
            people=Official.objects.filter(event=selection.event).order_by("position","name")
            if selection.event.meeting_id:
                people=people.exclude(category="评分裁判")
        origin=portal_origin("/terminal-health/",b"aerial-terminal-portal")
        devices=list(terminal_rows(scope.select_related("account","official","event").order_by("position","-account__is_active"),origin))
        for device in devices:
            fallback="未选派" if selection.event.meeting_id and device.position.startswith("J") else device.account.first_name
            device.display_name=assigned.get(device.position,fallback) if device.account.is_active else device.account.first_name
        ctx.update(devices=devices,
                   officials=people,panel=panel,positions=positions(selection.seats),entry_url=origin+"/join/" if origin else "")
    return ctx
