from io import BytesIO, StringIO
import csv
from django.contrib.admin.views.decorators import staff_member_required
from django.db.models import Max
from django.http import HttpResponse, HttpResponseForbidden, Http404
from django.shortcuts import get_object_or_404
from django.template.loader import render_to_string
from .models import Attempt, Bulletin, PublishedFile
from hashlib import sha256
from decimal import Decimal

ENTRY_NAME_HEADING = {"AE":"姓名", "AET":"队员姓名", "AES":"双人组合"}
RANK_NAME_HEADING = {**ENTRY_NAME_HEADING, "AET":"队伍"}


def freeze(attempt, issuer, withdrawn=False):
    """Caller holds the round lock until both score and bulletin commit."""
    from .models import Round
    r = Round.objects.select_for_update().get(pk=attempt.round_id)
    previous = Bulletin.objects.filter(round=r).order_by("-version").first()
    rows = {row["id"]:row for row in previous.content["rows"]} if previous else {}
    removed=Attempt.all_attempts.filter(round=r,status="取消编排").values_list("pk",flat=True)
    for key in removed: rows.pop(key,None)
    published = Attempt.objects.filter(round=r,status="已公布").prefetch_related("scorecard_set")
    if previous: published=published.filter(pk=attempt.pk)
    for a in published:
        rows[a.pk] = dict(id=a.pk, sequence=a.sequence,bib=a.bib,name=a.name,jump=a.jump,
                          unit=a.unit,team=a.team,member=a.member,code=a.code,dd=str(a.dd),ramp=(a.ramp+" ／ "+a.right_ramp if a.right_ramp else a.ramp),outcome=a.outcome,
                          score=str(a.score) if a.score is not None else "",
                          cards=[dict(seat=c.seat,values=c.values) for c in sorted(a.scorecard_set.all(),key=lambda c:c.seat)])
    if withdrawn:rows.pop(attempt.pk,None)
    data=dict(event=r.event.title,venue=r.event.venue,date=r.event.date_range,
              group=r.group,phase=r.name,discipline=r.discipline,basis=r.basis,
              rows=sorted(rows.values(),key=lambda x:(x["jump"],x["sequence"])))
    from .teams import roster_for
    roster=roster_for(r) if r.domestic_roster or r.discipline=="AET" else None
    teams={x["team"] if r.discipline=="AET" else x["bib"] for x in data["rows"]}
    data["members"]=[m for m in roster.members if m["team"] in teams] if roster else []
    data["members"]=[{k:v for k,v in m.items() if k!="athlete"} for m in data["members"]]
    names={m["team"]:m["team_name"] for m in data["members"] if m.get("team_name")}
    for row in data["rows"]:
        if row["team"] in names:row["unit"]=names[row["team"]]
    from .assignments import report_staff
    data["officials"]=report_staff(r)
    data["course"]=[{k:str(v) if v is not None else "" for k,v in row.items()} for row in r.event.venuemeasure_set.values("section","length","height","slope")]
    from django.utils import timezone
    local_time=lambda dt: timezone.localtime(dt).strftime("%Y-%m-%d %H:%M") if dt else ""
    data["metadata"]=[str(v) for v in [r.event.number,r.event.season,r.event.organizer,r.event.coorganizer,r.event.city,r.event.purpose] if v]
    for label,value in [("竞赛开始",local_time(r.start_time)),("竞赛结束",local_time(r.end_time)),("天气",r.weather)]:
        if value: data["metadata"].append(f"{label} {value}")
    for label,value in [("气温",r.air_temperature),("雪温",r.snow_temperature)]:
        if value is not None: data["metadata"].append(f"{label} {value} ℃")
    for label,value in [("观测时刻",local_time(r.measured_at)),("风向",r.wind_direction),("风速（米／秒）",r.wind_speed)]:
        if value is not None and value!="": data["metadata"].append(f"{label} {value}")
    from .ranking import ranking,previous_scores
    from .models import Advancement
    data["panel"]={"seats":r.seats,"precision":r.precision,"method":r.method}
    data["published_id"]=None if withdrawn else attempt.pk
    data["standings"]=[dict(bib=x["bib"],name=x["name"],rank=x["rank"],score=str(x["score"]) if x["score"] is not None else "",formula_score=str(x["formula_score"]) if x["formula_score"] is not None else "",formula_rank=x["formula_rank"],tie=list(map(str,x["tie"]))) for x in ranking(data["rows"],r,previous_scores(r))]
    data["complete"]=not Attempt.objects.filter(round=r).exclude(status="已公布").exists()
    data["overall"]=[]
    expected=set(range(1,r.jumps+1))
    roster={}
    for row in data["rows"]:
        roster.setdefault(row["bib"],set()).add(row["jump"])
    data["complete"] &= bool(roster) and all(jumps==expected for jumps in roster.values())
    if r.discipline=="AET":
        members={}
        for row in data["rows"]:
            members.setdefault((row["team"],row["jump"]),[]).append(row["member"])
        data["complete"] &= all(sorted(group)==[1,2,3] for group in members.values())
    if not r.quota and not r.all_advance and data["complete"]:
        stages=[(r.name,data["standings"])]
        certificate_sources={r.name:data}
        pending=[r]
        visited={r.pk}
        while pending:
            target=pending.pop(0)
            links=Advancement.objects.filter(target=target).select_related("source","bulletin").order_by("-source_id")
            for link in links:
                source=link.source
                if source.pk in visited: continue
                visited.add(source.pk)
                pending.append(source)
                source_data=link.bulletin.content
                stage=source_data.get("standings")
                if stage is None:
                    stage=[dict(bib=x["bib"],name=x["name"],rank=x["rank"],score=str(x["score"]) if x["score"] is not None else "") for x in ranking(source_data["rows"],source,previous_scores(source))]
                stages.append((source.name,stage))
                certificate_sources[source.name]=source_data
        seen=set()
        for phase,stage in stages:
            offset=len(seen)
            included=[x for x in stage if x["bib"] not in seen]
            rank=None
            for i,x in enumerate(included,1):
                if x["rank"] is not None and (i==1 or included[i-2]["rank"]!=x["rank"]): rank=offset+i
                data["overall"].append(dict(phase=phase,bib=x["bib"],name=x["name"],rank=x["rank"] if phase==r.name else rank if x["rank"] is not None else None,score=x["score"]))
                seen.add(x["bib"])
    from .certificate_data import snapshot
    certificate_members=data["members"]
    if r.discipline=="AES" and not certificate_members:
        certificate_roster=roster_for(r)
        if certificate_roster:certificate_members=certificate_roster.members
    data["certificates"]=snapshot(data,certificate_sources if data["overall"] else {r.name:data},certificate_members)
    bulletin=Bulletin.objects.create(round=r,version=previous.version+1 if previous else 1,content=data,issuer=issuer)
    from .cloud_publish import notify_publisher
    notify_publisher()

    return bulletin

def tabular(data):
    yield ["顺序","号码",ENTRY_NAME_HEADING[data["discipline"]],"跳次","动作","DD","台号","状态","跳分","裁判分卡"]
    for row in data["rows"]:
        cards="；".join(f"J{c['seat']} " + " / ".join(c["values"]) for c in row["cards"])
        yield [row[k] for k in ("sequence","bib","name","jump","code","dd","ramp","outcome","score")]+[cards]


def detail_groups(data):
    groups=[]
    if data["discipline"] not in ("AE","AET"):
        return groups
    for row in data["rows"]:
        seats={c["seat"]:list(map(Decimal,c["values"])) for c in row["cards"]}
        if set(seats)!=set(range(1,6)): continue
        lines=[]
        totals=[]
        for i,label in enumerate(("Air","Form","Landing")):
            order=sorted(seats,key=lambda n:(seats[n][i],n))
            effective=sum(seats[n][i] for n in order[1:-1])
            totals.append(effective)
            lines.append((label,[(seats[n][i],n in (order[0],order[-1])) for n in range(1,6)],effective))
        lines.append(("合计",[(sum(seats[n]),False) for n in range(1,6)],sum(totals)))
        groups.append((row,lines))
    return groups


def sync_details(data):
    if data.get("discipline")!="AES": return []
    from .rules import ACTION_FIELDS,SYNC_FIELDS
    details=[]
    panel=data.get("panel",{})
    for row in data["rows"]:
        cards=sorted(row["cards"],key=lambda c:c["seat"])
        seats=panel.get("seats",len(cards))
        if seats not in (5,7): continue
        action_count=seats-3
        member_rows=[]
        action_totals=[];sync_totals=[]
        for c in cards:
            n=c["seat"]
            values=list(map(Decimal,c["values"]))
            total=sum(values)
            is_action=n<=action_count
            (action_totals if is_action else sync_totals).append((total,n))
            side=("左侧" if n<=action_count//2 else "右侧") if is_action else "同步"
            fields=ACTION_FIELDS if is_action else SYNC_FIELDS
            member_rows.append(dict(seat=n,side=side,parts=list(zip([x[0] for x in fields],c["values"])),total=total))
        base=None
        if len(action_totals)==action_count and len(sync_totals)==3 and panel.get("precision"):
            order=sorted(action_totals)
            if seats==7 and panel.get("method")=="middle":
                drops={order[0][1],order[-1][1]}
                for c in member_rows: c["discarded"]=c["seat"] in drops
                action=sum(x[0] for x in order[1:-1])
            else:
                action=sum(x[0] for x in order)/(2 if seats==7 else 1)
            base=(action+sum(x[0] for x in sync_totals))*3/5
            if panel["precision"]=="tenth":
                from decimal import ROUND_DOWN
                base=base.quantize(Decimal(".1"),rounding=ROUND_DOWN)
        details.append((row,member_rows,base))
    return details


@staff_member_required
def bulletin(request,pk,fmt):
    from .views import role
    if role(request.user) not in ("管理员","裁判长","播报员"): return HttpResponseForbidden()
    from .models import Round
    from .pairing import scoped_rounds
    b=get_object_or_404(Bulletin,pk=pk,round__in=scoped_rounds(request.user,Round.objects.all()))
    rows=list(tabular(b.content))
    cached=PublishedFile.objects.filter(bulletin=b,format=fmt).first()
    if cached:
        mime={"html":"text/html; charset=utf-8","pdf":"application/pdf","xlsx":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet","csv":"text/csv; charset=utf-8"}[fmt]
        payload=bytes(cached.payload)
    elif fmt in ("html","pdf"):
        html=render_to_string("competition/bulletin.html",dict(b=b,data=b.content,headers=rows[0],rows=rows[1:],rank_name_heading=RANK_NAME_HEADING[b.content["discipline"]],details=detail_groups(b.content),sync=sync_details(b.content)))
        if fmt=="html":
            payload=html.encode()
            mime="text/html; charset=utf-8"
        else:
            from weasyprint import HTML
            from .pdf_fonts import embed_cid_fonts
            payload=HTML(string=html).write_pdf(finisher=embed_cid_fonts)
            mime="application/pdf"
    elif fmt=="xlsx":
        from openpyxl import Workbook
        book=Workbook()
        sheet=book.active
        sheet.title="分轮成绩"
        sheet.append([b.content["event"],b.content["group"],b.content["phase"],f"v{b.version}"])
        for row in rows:
            sheet.append(row)
            for cell in sheet[sheet.max_row]:
                if cell.data_type=="f": cell.data_type="s"
        sheet.freeze_panes="C3"
        for title,key in [("本轮排名","standings"),("总成绩","overall")]:
            if not b.content.get(key): continue
            ranks=book.create_sheet(title)
            ranks.append(["阶段","名次","号码",RANK_NAME_HEADING[b.content["discipline"]],"成绩"])
            for row in b.content[key]:
                ranks.append([row.get("phase",b.content["phase"]),row["rank"],row["bib"],row["name"],row["score"]])
                for cell in ranks[ranks.max_row]:
                    if cell.data_type=="f": cell.data_type="s"
        if b.content.get("members"):
            members=book.create_sheet("报名成员")
            members.append(["队号","报队单位","位置","号码","姓名","性别","实际单位"])
            for m in b.content["members"]:
                members.append([m[k] for k in ("team","owner","slot","bib","name","gender","unit")])
                for cell in members[members.max_row]: cell.data_type="s"
        if b.content.get("metadata") or b.content.get("officials"):
            conditions=book.create_sheet("竞赛资料与执裁名单")
            conditions.append(["竞赛资料",b.content["group"],b.content["phase"]])
            for item in b.content.get("metadata",[]): conditions.append([item])
            conditions.append([])
            conditions.append(["人员类别","职务／席位","姓名","单位"])
            for person in b.content.get("officials",[]):
                conditions.append([person.get(k,"") for k in ("category","position","name","unit")])
            for column,width in (("A",38),("B",22),("C",22),("D",24)):
                conditions.column_dimensions[column].width=width
            for row in conditions:
                for cell in row:
                    if cell.data_type=="f":cell.data_type="s"
        buf=BytesIO()
        book.save(buf)
        payload=buf.getvalue()
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    elif fmt=="csv":
        buf=StringIO()
        writer=csv.writer(buf)
        for row in rows:
            writer.writerow(["'"+v if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")) else v for v in row])
        payload=buf.getvalue().encode("utf-8-sig")
        mime="text/csv; charset=utf-8"
    else: raise Http404()
    if not cached:
        saved,_=PublishedFile.objects.get_or_create(bulletin=b,format=fmt,defaults=dict(payload=payload,sha256=sha256(payload).hexdigest()))
        payload=bytes(saved.payload)
    response=HttpResponse(payload,content_type=mime)
    if fmt=="html":
        response["Content-Security-Policy"]="sandbox; default-src 'none'; style-src 'unsafe-inline'"
        return response
    response["Content-Disposition"]=f'attachment; filename="round-{b.round_id}-v{b.version}.{fmt}"'
    return response
