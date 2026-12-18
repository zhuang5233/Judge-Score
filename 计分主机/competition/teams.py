import csv
from collections import Counter, defaultdict
from io import StringIO
from django.contrib.admin.views.decorators import staff_member_required
from django.db import transaction
from django.http import HttpResponseBadRequest,HttpResponseForbidden,HttpResponse
from django.shortcuts import get_object_or_404, render,redirect
from .models import Attempt,Event,Round,TeamRoster

COLUMNS=("队号","报队单位","位置","报名编号","号码","姓名","性别","实际单位")
KEYS=("team","owner","slot","athlete","bib","name","gender","unit")

def roster_for(r):
    return TeamRoster.objects.filter(event_id=r.event_id,discipline=r.discipline,group=r.group).first()

def display_teams(r):
    roster=roster_for(r) if r and r.discipline=="AET" else None
    return {m["team"]:m["team_name"] for m in roster.members if m.get("team_name")} if roster else {}

def parse_members(text,discipline):
    if len(text)>1_000_000: raise ValueError("报名表超过大小限制")
    reader=csv.reader(StringIO(text),delimiter="\t" if "\t" in text.partition("\n")[0] else ",")
    if next(reader,[])!=list(COLUMNS): raise ValueError("表头与页面样表不一致")
    teams=defaultdict(list)
    identities=set()
    bibs=set()
    for line,row in enumerate(reader,2):
        if not any(row): continue
        if len(row)!=len(KEYS): raise ValueError(f"第 {line} 行列数错误")
        member=dict(zip(KEYS,(v.strip() for v in row)))
        if not all(v for k,v in member.items() if k!="bib" or member["slot"]!="替补") or any(len(v)>100 for v in member.values()):
            raise ValueError(f"第 {line} 行字段为空或过长")
        if member["gender"] not in ("男","女"): raise ValueError(f"第 {line} 行性别无效")
        if member["athlete"] in identities or (member["bib"] and member["bib"] in bibs):
            raise ValueError(f"第 {line} 行报名编号或号码重复")
        identities.add(member["athlete"])
        bibs.add(member["bib"])
        teams[member["team"]].append(member)
    if not teams: raise ValueError("请录入至少一队")
    counts=Counter()
    for team,rows in teams.items():
        owner=rows[0]["owner"]
        if any(m["owner"]!=owner for m in rows): raise ValueError(f"{team} 报队单位不一致")
        active=[m for m in rows if m["slot"]!="替补"]
        reserves=[m for m in rows if m["slot"]=="替补"]
        slots=sorted(m["slot"] for m in active)
        genders={m["gender"] for m in active}
        if discipline=="AET":
            if slots!=["1","2","3"] or len(genders)!=2: raise ValueError(f"{team} 需三名正选并包含男女队员")
            if len({m["gender"] for m in reserves})!=len(reserves): raise ValueError(f"{team} 男女替补各限一名")
            if all(m["unit"]!=owner for m in active): raise ValueError(f"{team} 缺少报队单位正选")
            counts[owner]+=1
        else:
            if slots!=["右","左"] or len(reserves)>1 or len({m["gender"] for m in rows})!=1:
                raise ValueError(f"{team} 需同一性别的左右两名正选、至多一名替补")
            if any(m["unit"]!=owner for m in rows): raise ValueError(f"{team} 成员单位不一致")
            counts[owner,active[0]["gender"]]+=1
    if any(n>2 for n in counts.values()):
        raise ValueError("超出单位报队数")
    return [m for rows in teams.values() for m in rows]

def check_round(r,lock=False):
    from .ranking import check_qualification_sources
    check_qualification_sources(r)
    if r.discipline=="AE": return []
    if not r.domestic_roster and not roster_for(r): return []
    Event.objects.select_for_update().get(pk=r.event_id)
    roster=roster_for(r)
    if not roster: raise ValueError("请先登记本组正式成员及替补")
    if r.domestic_roster:
        buf=StringIO()
        writer=csv.writer(buf)
        writer.writerow(COLUMNS)
        writer.writerows([m[k] for k in KEYS] for m in roster.members)
        parse_members(buf.getvalue(),r.discipline)
    teams=defaultdict(dict)
    for member in roster.members:
        if member["slot"]!="替补": teams[member["team"]][member["slot"]]=member
    expected={"1","2","3"} if r.discipline=="AET" else {"左","右"}
    for team,slots in teams.items():
        if set(slots)!=expected: raise ValueError(f"{team} 的正选位置尚未填齐")
    by_jump=defaultdict(list)
    for a in Attempt.objects.filter(round=r):
        team=a.team if r.discipline=="AET" else a.bib
        if team not in teams: raise ValueError(f"出场单中的 {team} 未登记")
        if r.discipline=="AET":
            m=teams[team].get(str(a.member))
            if not m or (m["bib"],m["name"],m["unit"])!=(a.bib,a.name,a.unit): raise ValueError(f"{team} 成员与正式报名不符")
        by_jump[team,a.jump].append(a.member)
    present={team for team,jump in by_jump}
    if not r.qualifications.exists() and present!=set(teams):
        raise ValueError("本轮出场队伍与报名队伍不一致")
    for team in present:
        for jump in range(1,r.jumps+1):
            slots=by_jump[team,jump]
            if (r.discipline=="AES" and len(slots)!=1) or (r.discipline=="AET" and set(slots)!={1,2,3}) or len(slots)>3:
                raise ValueError(f"{team} 第 {jump} 跳出场人数不符")
    if not present: raise ValueError("本轮出场单为空")
    if lock and not roster.locked:
        roster.locked=True
        roster.save(update_fields=["locked"])
    return [m for m in roster.members if m["team"] in present]

@staff_member_required
def team_entry(request,pk):
    if not request.user.is_superuser: return HttpResponseForbidden()
    r=get_object_or_404(Round,pk=pk,domestic_roster=True,discipline__in=["AET","AES"])
    roster=roster_for(r)
    error=""
    if request.method=="POST":
        text=request.POST.get("members","")
        try:
            with transaction.atomic():
                Event.objects.select_for_update().get(pk=r.event_id)
                roster=roster_for(r)
                if roster and roster.locked and not r.event.meeting_id: return HttpResponse("名单已锁定",status=409)
                if request.POST.get("version")!=str(roster.version if roster else 0): return HttpResponse("报名名单已更新，请刷新核对",status=409)
                members=parse_members(text,r.discipline)
                if not roster: roster=TeamRoster(event=r.event,group=r.group,discipline=r.discipline)
                if r.event.meeting_id:
                    from .registration import save_members
                    save_members(r,roster,members,request.user)
                else:
                    roster.members=members
                    roster.version+=1
                    roster.editor=request.user
                    roster.save()
            return redirect(request.path)
        except ValueError as exc: error=str(exc)
    else:
        buf=StringIO()
        writer=csv.writer(buf)
        writer.writerow(COLUMNS)
        for m in roster.members if roster else []: writer.writerow([m[k] for k in KEYS])
        text=buf.getvalue()
    return render(request,"competition/team_entry.html",dict(r=r,roster=roster,text=text,error=error),status=400 if error else 200)
