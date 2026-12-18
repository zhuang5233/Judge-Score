from collections import defaultdict
from decimal import Decimal
from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpResponse,HttpResponseBadRequest,HttpResponseForbidden
from django.shortcuts import redirect,get_object_or_404
from django.db import transaction
from django.core.exceptions import ValidationError
from django.views.decorators.http import require_POST
from .models import Advancement,Attempt,Bulletin,Round

def ranking(rows,r,previous=None):
    previous=previous or {}
    groups=defaultdict(lambda: defaultdict(list))
    for row in rows:
        key=row.get("team") if r.discipline=="AET" else row["bib"]
        if not key: raise ValueError("缺少队号，须先核对编排")
        groups[key][row["jump"]].append(row)
    results=[]
    final_dnfs=set()
    for bib,jumps in groups.items():
        scores=[]
        measures=[]
        for number,entries in jumps.items():
            if r.discipline=="AET":
                if sorted((x.get("member") or 0) for x in entries)!=[1,2,3]:
                    continue
            elif len(entries)!=1: raise ValueError("同一号码同一跳次存在重复记录")
            values=[Decimal(x["score"]) for x in entries if x["score"]!=""]
            if values and all(x["score"]!="" or x["outcome"]=="退赛" for x in entries):
                score=sum(values)
                scores.append(score)
                parts=()
                if r.discipline=="AE":
                    row=entries[0]
                    cols=list(zip(*(c["values"] for c in row["cards"])))
                    clean=[sum(sorted(map(Decimal,col))[1:-1]) for col in cols]
                    if len(clean)==3: parts=(sum(clean),clean[1],clean[2],-Decimal(row["dd"]))
                elif r.discipline=="AES":
                    parts=(sum(sum(map(Decimal,c["values"])) for c in entries[0]["cards"][-3:]),)
                elif r.discipline=="AET":
                    parts=tuple(sorted(values,reverse=True))
                measures.append((score,parts))
        score=(sum(scores) if r.aggregation=="sum" else max(scores)) if scores else None
        if r.carry_score:
            score=score+Decimal(previous[bib]) if score is not None and bib in previous else None
        if score is None and r.name.startswith("决赛"):
            outcomes={x["outcome"] for group in jumps.values() for x in group if x["score"]==""}
            if outcomes=={"DNF"} and (r.discipline!="AET" or all(len(group)==3 for group in jumps.values())):
                final_dnfs.add(bib)
        tie=()
        if measures:
            tie=max(measures)[1] if r.aggregation=="best" else tuple(map(sum,zip(*(parts for _,parts in measures))))
        if r.discipline=="AET":
            tie=((Decimal(previous[bib]),) + tie) if bib in previous else (() if not previous else (Decimal("-1"),)+tie)
        results.append(dict(tie=tie,bib=bib,name=bib if r.discipline=="AET" else entries[0]["name"],score=score))
    results.sort(key=lambda x:(x["score"] is None,-(x["score"] or 0),tuple(-v for v in x["tie"]),x["bib"]))
    for i,row in enumerate(results):
        row["rank"]=None if row["score"] is None else (results[i-1]["rank"] if i and (row["score"],row["tie"])==(results[i-1]["score"],results[i-1]["tie"]) else i+1)
    for row in results:
        override=r.result_overrides.get(row["bib"],{})
        row["formula_score"],row["formula_rank"]=row["score"],row["rank"]
        if row["formula_score"] is not None and "score" in override: row["score"]=Decimal(override["score"])
    if any("score" in item for item in r.result_overrides.values()):
        results.sort(key=lambda x:(x["score"] is None,-(x["score"] or 0),tuple(-v for v in x["tie"]),x["bib"]))
        for i,row in enumerate(results):
            row["rank"]=None if row["score"] is None else (results[i-1]["rank"] if i and (row["score"],row["tie"])==(results[i-1]["score"],results[i-1]["tie"]) else i+1)
    for row in results:
        override=r.result_overrides.get(row["bib"],{})
        if row["formula_score"] is not None and "rank" in override:row["rank"]=override["rank"]
    if final_dnfs:
        # A DNF occupies a placing, but never supplies a numeric score or a qualifier.
        scored=[row["rank"] for row in results if row["score"] is not None]
        last=max(len(scored),max(scored,default=0))+1
        for row in results:
            if row["bib"] in final_dnfs:
                row["formula_rank"]=len(scored)+1
                row["rank"]=last
    results.sort(key=lambda x:(x["rank"] is None,x["rank"] or 0))
    return results

def unit_key(entry,discipline):
    return entry.team if discipline=="AET" else entry.bib


def eligible_for_advance(standings,source):
    eligible=[v.copy() for v in standings if v["rank"] and v["score"] not in (None,"")]
    taken=set()
    if source.next_phase:
        earlier=Advancement.objects.filter(target__event_id=source.event_id,target__discipline=source.discipline,
            target__group=source.group,target__name=source.next_phase).exclude(source=source)
        for units in earlier.values_list("units",flat=True): taken.update(units or [])
    if taken:
        eligible=[v for v in eligible if v["bib"] not in taken]
        previous_rank=None
        for i,row in enumerate(eligible,1):
            original=row["rank"]
            if original!=previous_rank: position=i
            previous_rank=original
            row["rank"]=position
    return eligible


def write_qualifiers(source,target,units,entries,snapshot,operator,basis,rebuild):
    links=Advancement.objects.filter(target=target)
    existing=links.filter(source=source).first()
    starts=Attempt.objects.filter(round=target)
    if target.startlist_set.exists() or starts.exclude(status="就绪").exists() or starts.filter(record__isnull=False).exists() or target.promotions.exists():
        raise ValueError(f"{target.name} 已发布出发单或已有比赛操作，无法重编")
    if starts.exists() and not links.exists():
        raise ValueError(f"{target.name} 已有手工编排")
    if existing:
        if existing.bulletin_id==snapshot.pk: raise ValueError("该版公告已编排")
        if not rebuild: raise ValueError("请核对新版公告并勾选重新编排")
        if existing.units is not None:
            starts.filter(**{("team__in" if source.discipline=="AET" else "bib__in"):existing.units}).delete()
        else:
            starts.delete()
    occupied={unit_key(a,source.discipline) for a in starts}
    if occupied.intersection(units):
        raise ValueError("晋级名单与已入围名单重复，请核对来源")
    from django.db.models import Max
    from .teams import roster_for
    from .difficulty import difficulty
    seq=starts.aggregate(last=Max("sequence"))["last"] or 0
    roster=roster_for(source) if source.domestic_roster and source.discipline=="AET" else None
    genders={m["bib"]:m["gender"] for m in roster.members} if roster else {}
    members=defaultdict(list)
    for a in entries:
        if a.jump==1: members[unit_key(a,source.discipline)].append(a)
    for unit in units:
        for a in sorted(members[unit],key=lambda v:(genders.get(v.bib)=="男",v.member or 0)):
            seq+=1

            for jump in range(1,target.jumps+1):
                from .declarations import for_jump
                data=for_jump(a.registration,target,jump) if target.event.meeting_id else dict(code=a.code,dd=a.dd if a.dd_manual or target.dd_table!="fis20230623" else difficulty(a.code,a.dd_category,target.event),ramp=a.ramp,dd_category=a.dd_category,dd_manual=a.dd_manual)
                Attempt.objects.create(round=target,jump=jump,sequence=seq,bib=a.bib,name=a.name,unit=a.unit,team=a.team,member=a.member,registration=a.registration,**data)
    links.update_or_create(source=source,target=target,defaults=dict(units=units,bulletin=snapshot,operator=operator,basis=basis))


def skipped_qualifier(r,visited=None):
    if Attempt.objects.filter(round=r).exists(): return False
    visited=set() if visited is None else visited
    if r.pk in visited: return False
    feeder=Round.objects.filter(event_id=r.event_id,discipline=r.discipline,group=r.group,repechage=r.name).first()
    if not feeder: return False
    link=Advancement.objects.filter(source=feeder,target=r).first()
    return not link.units if link else skipped_qualifier(feeder,visited|{r.pk})


def check_qualification_sources(target):
    # A final may have a provisional list while the next qualifier is still running.
    from django.db.models import Q
    sources=Round.objects.filter(event_id=target.event_id,discipline=target.discipline,group=target.group).filter(Q(next_phase=target.name)|Q(repechage=target.name))
    if not sources.filter(repechage__gt="").exists() and not target.carry_score: return
    for source in sources:
        if skipped_qualifier(source): continue
        if not Advancement.objects.filter(source=source,target=target).exists():
            raise ValueError(f"请先完成{source.name}的晋级编排")


def needs_publication(source,pending):
    if not pending:
        return False
    if source.phase!="完赛" or any(a.status!="已确认" or not a.outcome for a in pending):
        return True
    # Legacy corrections keep the original outcome and published row until advancement.
    snapshot=source.bulletin_set.order_by("-version").first()
    published={row["id"] for row in snapshot.content["rows"]} if snapshot else set()
    return any(a.pk not in published for a in pending)


@staff_member_required
@require_POST
def advance(request,pk):
    if not request.user.is_superuser: return HttpResponseForbidden()
    try:
        target_id=int(request.POST["target"])
        with transaction.atomic():
            source=get_object_or_404(Round,pk=pk)
            rounds=list(Round.objects.select_for_update().filter(event_id=source.event_id,group=source.group,discipline=source.discipline).order_by("pk"))
            source=next(r for r in rounds if r.pk==pk)
            target=next((r for r in rounds if r.pk==target_id),None)
            if not target or source.pk==target.pk or not (source.quota or source.all_advance):
                raise ValueError("晋级来源、目标或赛事状态无效")
            if source.event.archived:
                return HttpResponse("请先在赛事库取消归档",status=409)
            if "version" in request.POST:
                latest=source.bulletin_set.order_by("-version").values_list("version",flat=True).first()
                if request.POST["version"]!=str(latest):
                    return HttpResponse("成绩公告已更新，请刷新核对后再晋级",status=409)
            if source.next_phase and source.next_phase!=target.name: raise ValueError("目标与建赛时登记的晋级路线不符")
            check_qualification_sources(source)
            entries=list(Attempt.objects.filter(round=source).select_related("registration").order_by("jump","sequence"))
            if not entries: raise ValueError("本轮尚无出场结果")
            pending=[a for a in entries if a.status!="已公布"]
            if pending:
                if needs_publication(source,pending):
                    raise ValueError("须先公布本轮全部出场结果，请在主控结束本轮或处理未完成的出场")
                from .run_state import publish_current
                for a in pending: publish_current(a,request.user)
            snapshot=Bulletin.objects.filter(round=source).latest("version")
            rows=snapshot.content["rows"]
            counts=defaultdict(set)
            for row in rows: counts[row["bib"]].add(row["jump"])
            if any(v!=set(range(1,source.jumps+1)) for v in counts.values()): raise ValueError("有参赛者未完成全部规定跳次")
            previous=previous_scores(source)
            eligible=eligible_for_advance(snapshot.content["standings"] if "standings" in snapshot.content else ranking(rows,source,previous),source)
            withdrawn={unit_key(a,source.discipline) for a in entries if a.registration_id and a.registration.removed}
            eligible=[item for item in eligible if item["bib"] not in withdrawn]
            ranks=[v for v in eligible if source.all_advance or v["rank"]<=source.quota]
            if not ranks and not target.qualifications.exclude(source=source).exists(): raise ValueError("没有有效晋级名单")
            decision=request.POST.get("decision","").strip()
            if not source.all_advance and len(ranks)>source.quota and source.tie_policy=="hold":
                chosen=set(request.POST.getlist("chosen"))
                boundary=ranks[source.quota-1]["rank"]
                tied={x["bib"] for x in ranks if x["rank"]==boundary}
                places=source.quota-sum(x["rank"]<boundary for x in ranks)
                if len(chosen)!=places or not chosen<=tied:
                    raise ValueError("请按剩余名额勾选晋级线并列者中的号码")
                ranks=[v for v in ranks if v["rank"]<boundary or v["bib"] in chosen]
            basis=request.POST.get("basis","").strip()
            basis=(basis+" · " if basis else "")+f"计划 {source.quota if not source.all_advance else '全员'}，合格 {len(eligible)}，实际 {len(ranks)}"
            if decision:basis+=" · 现场决定："+decision
            if source.start_order=="reverse":ranks.reverse()
            elif source.start_order=="draw":
                from secrets import SystemRandom
                SystemRandom().shuffle(ranks)
            elif source.start_order=="original":
                positions={}
                for entry in entries:positions.setdefault(entry.team if source.discipline=="AET" else entry.bib,entry.sequence)
                ranks.sort(key=lambda v:positions[v["bib"]])
            basis+=" · "+source.get_start_order_display()+"："+"、".join(v["bib"] for v in ranks)
            units=[v["bib"] for v in ranks]
            rebuild=request.POST.get("rebuild")=="1"
            write_qualifiers(source,target,units,entries,snapshot,request.user,basis,rebuild)
            if source.repechage:
                following=next(r for r in rounds if r.name==source.repechage)
                qualified=set(units)
                for saved in target.qualifications.values_list("units",flat=True): qualified.update(saved or [])
                remaining=list(dict.fromkeys(unit_key(a,source.discipline) for a in entries if unit_key(a,source.discipline) not in withdrawn and (source.repeat_qualified or unit_key(a,source.discipline) not in qualified)))
                write_qualifiers(source,following,remaining,entries,snapshot,request.user,"后续预赛出场名单",rebuild)
                if remaining: target=following
        return redirect(f"/?round={target.pk}")
    except (ValueError,KeyError,ValidationError) as exc: return HttpResponseBadRequest(str(exc))


def previous_scores(round_obj):
    scores={}
    for link in Advancement.objects.filter(target=round_obj).select_related("bulletin","source"):
        rows=link.bulletin.content.get("standings")
        if rows is None: rows=ranking(link.bulletin.content["rows"],link.source)
        for row in rows:
            if row["score"] not in (None,"") and (link.units is None or row["bib"] in link.units):
                scores[row["bib"]]=Decimal(row["score"])
    return scores


@staff_member_required
@require_POST
@transaction.atomic
def correct_standings(request,pk):
    if not request.user.is_superuser:return HttpResponseForbidden()
    from .models import Record
    from .rules import number
    from .reports import freeze
    r=get_object_or_404(Round.objects.select_for_update(),pk=pk)
    if r.event.archived:
        return HttpResponse("请先在赛事库取消归档",status=409)
    edition=r.bulletin_set.order_by("-version").first()
    if not edition or str(edition.version)!=request.POST.get("version"):return HttpResponseBadRequest("成绩版本已变更，请刷新")
    key=request.POST.get("bib","")
    label="team" if r.discipline=="AET" else "bib"
    a=Attempt.objects.filter(round=r,status="已公布",**{label:key}).first()
    if not a:return HttpResponseBadRequest("本轮没有该已发布参赛单位")
    old=r.result_overrides.get(key,{})
    new={}
    try:
        if request.POST.get("op")!="restore":
            if request.POST.get("score"):
                score=number(request.POST["score"])
                if not 0<=score<1000000 or score.as_tuple().exponent < -2:raise ValueError("总分无效")
                new["score"]=str(score)
            if request.POST.get("rank"):
                rank=int(request.POST["rank"])
                if not 1<=rank<=len(edition.content["standings"]):raise ValueError("名次超出参赛范围")
                new["rank"]=rank
            if not new:raise ValueError("请填写改定的总分或名次")
            row=next((s for s in edition.content["standings"] if s["bib"]==key),None)
            if not row or row.get("formula_score",row["score"]) in ("",None):
                raise ValueError("该选手尚无有效成绩，请先在控制台核对比赛状态")
            new=old|new
    except ValueError as exc:return HttpResponseBadRequest(str(exc))
    if new:r.result_overrides[key]=new
    else:r.result_overrides.pop(key,None)
    r.save(update_fields=["result_overrides"])
    freeze(a,request.user)
    Record.objects.create(attempt=a,operator=request.user,note=f"publish · 排名更正 {key} {old} → {new}")
    return redirect(f"/?page=rank&round={pk}")
