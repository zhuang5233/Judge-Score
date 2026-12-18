"""Group-specific team numbering and shared panels."""
from collections import defaultdict
from uuid import uuid4

from . import registration as reg, meeting_athletes as old
from . import meeting_staff
from .models import Attempt, RoundOfficial, Round, Registration

SLOTS={"AES":("左","右","替补"),"AET":("1","2","3","男替补","女替补")}


def member_bib(team,slot):
    if team.startswith("待编-") or slot.endswith("替补"):
        return ""
    return team+"-"+{"左":"1","右":"2"}.get(slot,slot)


def by_team(members):
    result=defaultdict(list)
    for member in members:
        result[member["team"]].append(member)
    return result


def team_action(m,r,data,user):
    if r.discipline not in SLOTS:
        raise ValueError("请选择混合团体或双人同步")
    roster=reg.roster_for_edit(r)
    if "version" in data and str(roster.version)!=data["version"]:
        raise ValueError("组队已更新，请刷新")
    teams=by_team(roster.members)
    number=data.get("team","").strip()
    if number and number not in teams:
        raise ValueError("队号已变更")
    if data["op"] in ("renumber","number_pending"):
        first=int(data["first"])
        if not 1<=first<=999999:
            raise ValueError("请核对起始队号")
        order=list(teams)
        if r.discipline=="AET":
            order.sort(key=lambda t:(teams[t][0]["owner"],teams[t][0].get("team_name","")))
        if data["op"]=="number_pending":
            numbers={t:t for t in order if not t.startswith("待编-")}
            for t in order:
                if t in numbers:
                    continue
                while str(first) in teams:
                    first+=1
                numbers[t]=str(first)
                first+=1
        else:
            numbers={t:str(i) for i,t in enumerate(order,first)}
        if any(v.isdecimal() and int(v)>999999 for v in numbers.values()):
            raise ValueError("请核对起始队号")
    elif data["op"]=="remove_team":
        if not number:
            raise ValueError("未指定队伍")
        del teams[number]
        numbers={t:t for t in teams}
    else:
        numbers={t:t for t in teams}
        if not number:
            number='待编-'+uuid4().hex[:14] if data.get('number')=='' else str(next(n for n in range(1,len(teams)+2) if str(n) not in teams))
        value=data.get("number",number).strip() or number
        pending = number.startswith("待编-") and value==number
        if not pending and (not value.isdecimal() or not 1<=int(value)<=999999 or (value!=number and value in teams)):
            raise ValueError("队号重复或无效")
        numbers[number]=value
        owner=data["owner"].strip()
        prior={v.get("pool_key",v["athlete"]):v["athlete"] for v in roster.members}
        original=teams[number][0] if number in teams else {}
        team_name=data.get("team_name",original.get("team_name","")).strip()
        if r.discipline=="AET":
            from .models import OnlineEntry
            proposals=OnlineEntry.objects.filter(event=r.event).values_list("proposals",flat=True).first()
            reg.check_team_name(r,owner,team_name,roster.members,proposals or {},editing=number)
        teams[number]=[]
        for slot in SLOTS[r.discipline]:
            key=data.get(slot)
            if not key:
                continue
            if key not in m.athletes:
                raise ValueError("运动员已变更")
            p=m.athletes[key]
            old.check_group(r,p)
            if slot in ("男替补","女替补") and slot[0]!=p["sex"]:
                raise ValueError("替补性别不符")
            teams[number].append(dict(team=number,owner=owner,athlete=prior.get(key,key),pool_key=key,
                 name=p["name"],gender=p["sex"],unit=p["unit"],slot="替补" if slot.endswith("替补") else slot))
            if r.discipline=="AET" and team_name:
                teams[number][-1]["team_name"]=team_name
        if not teams[number]:
            raise ValueError("请选择队员")
    save_numbered_teams(r,roster,teams,numbers,user)


def save_numbered_teams(r,roster,teams,numbers,user):
    members=[dict(v,team=numbers[t],bib=member_bib(numbers[t],v["slot"])) for t,team in teams.items() for v in team]
    if members:
        old.validate_team(r,members)
    if members==roster.members:
        return
    # Stage changed numbers inside the transaction so two members can swap places.
    before=reg.team_units(roster.members,r)
    after=reg.team_units(members,r)
    moves=[]
    for row in reg.entries(r):
        if row.code not in before:
            continue
        dest=numbers.get(row.code) if r.discipline=="AES" else row.code
        target=after.get(dest)
        if not target or target!=before[row.code] or dest!=row.code:
            attempts=Attempt.objects.filter(registration=row)
            if attempts.exclude(status__in=["就绪","取消编排"]).exists() or attempts.filter(scorecard__isnull=False).exists():
                raise ValueError("该队已有比赛记录，不能调整已使用的号码或位置")
            token=uuid4().hex[:18]
            if target:
                moves.append((row.pk,dest))
                Registration.objects.filter(pk=row.pk).update(bib="",code=token)
                attempts.update(bib=token)
            else:
                reg.remove_registration(row,user)
    for pk,dest in moves:
        Registration.objects.filter(pk=pk).update(code=dest)
    if r.discipline=="AES":
        roster.members=[dict(v,team=numbers.get(v["team"],v["team"])) for v in roster.members]
    reg.save_members(r,roster,members,user)


def roles(stage):
    count=max(stage.event.round_set.filter(group=stage.group,discipline=stage.discipline).values_list("seats",flat=True))
    return ["技术代表","竞赛长","裁判长",*[f"J{i}" for i in range(1,count+1)]]


def panel_role(link):
    return link.role or meeting_staff.legacy_seat(link.official)


def panel_rows(stage):
    rows=[]
    for link in stage.roundofficial_set.select_related("official"):
        person=link.official
        role=panel_role(link)
        if role:
            person.position=role
        elif person.category=="评分裁判" and stage.event.meeting_id:
            continue
        rows.append(person)
    return rows


def seat_person(stage,role):
    return next((p for p in panel_rows(stage) if p.position==role),None)


def report_staff(stage):
    people=panel_rows(stage)
    if not people and not stage.roundofficial_set.exists():
        people=stage.event.official_set.all()
        if stage.event.meeting_id:
            people=people.exclude(category="评分裁判")
    return [dict(category=p.category,position=p.position,name=p.name,unit=p.unit) for p in people]


def panel_action(m,r,data):
    staff=meeting_staff.choices(m,r.event)
    selected={}
    available=roles(r)
    if data.get("source"):
        source=Round.objects.filter(event__meeting=m,event__archived=False,pk=data["source"]).first()
        if not source:
            raise ValueError("请选择本届比赛")
        by_identity={meeting_staff.identity(p):key for key,p in staff.items()}
        for link in source.roundofficial_set.select_related("official"):
            role=panel_role(link)
            if link.official.category=="评分裁判" and role not in available:
                continue
            key=by_identity.get(meeting_staff.identity(link.official))
            if not key:
                raise ValueError("人员库已变化，请重新分配")
            if key in selected or (role and role in selected.values()):
                raise ValueError("原名单存在重复选派，请重新分配")
            selected[key]=role
    else:
        for role in available:
            key=data.get(role)
            if not key:
                continue
            p=staff.get(key)
            if not p or key in selected or role.startswith("J")!=(p.category=="评分裁判"):
                raise ValueError("请核对岗位及重复选派的人员")
            selected[key]=role
        for key in data.getlist("extra"):
            if key not in staff or staff[key].category=="评分裁判":
                raise ValueError("请核对其他官员")
            selected.setdefault(key,"")
    if not selected:
        raise ValueError("请先选择执裁人员")
    for key in selected:
        if not staff[key].pk:
            staff[key].save()
    stages=r.event.round_set.filter(group=r.group,discipline=r.discipline)
    RoundOfficial.objects.filter(round__in=stages).delete()
    RoundOfficial.objects.bulk_create([RoundOfficial(round=s,official=staff[k],role=v) for s in stages for k,v in selected.items()])
