"""Public team access. The venue database makes every final decision."""
import hashlib
import logging
import re
import secrets
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4
from zipfile import BadZipFile

from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import cloud_publish, registration, teams
from .course_forms import kicker_initial
from .declarations import save_declaration
from .difficulty import event_table
from .models import Attempt, CloudConnection, Declaration, Event, OnlineEntry, OnlineEntryReceipt, Registration, Round


FORMATS = {"AE": "个人", "AET": "混合团体", "AES": "双人同步"}
SLOTS = {"AET": ("1", "2", "3", "女替补", "男替补"), "AES": ("左", "右", "替补")}
SEX = {"女": "F", "男": "M"}
logger = logging.getLogger(__name__)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def personal_pool(event):
    if event.meeting_id and event.meeting.athletes is not None:
        return [SimpleNamespace(pk=key,code=key,discipline="POOL",group=p["age"],name=p["name"],
                                unit=p["unit"],sex=p["sex"],bib="",revision=digest(str(sorted(p.items())))[:12])
                for key,p in event.meeting.athletes.items() if p["sex"] in SEX]
    scope = Q(event=event, discipline="WEB")
    if event.meeting_id:
        scope |= Q(event__meeting_id=event.meeting_id, discipline="AE", event__archived=False)
    return Registration.objects.filter(scope, removed=False, sex__in=SEX, status="已确认").order_by("-discipline", "pk")


def band(group):
    name = re.sub(r"^(男子|女子|混合团体|混合|男|女)", "", group)
    return name.strip(" ·_－-").removesuffix("组")


def candidates(pool, stage):
    age = band(stage.group)
    gender = registration.group_sex(stage)
    rows = {}
    for row in pool:
        if row.discipline=="POOL":
            from .directory import age_of
            if (age_of(stage.group) and row.group!=age_of(stage.group)) or (gender and row.sex!=gender):
                continue
        elif (not row.bib or (row.group != stage.group if row.discipline == "WEB" else band(row.group) != age)
                or (gender and row.sex != gender)):
            continue
        identity = row.code if row.discipline=="POOL" else (row.name, row.unit, row.sex, row.bib)
        if identity not in rows:
            rows[identity] = dict(id=f"{row.pk}.{row.revision}", athlete=row.code, name=row.name,
                                  unit=row.unit, gender=row.sex, bib=row.bib)
    return list(rows.values())


def rounds(event):
    return list(Round.objects.filter(event=event).order_by("pk"))


def units(event):
    team_stages = [stage for stage in rounds(event) if stage.discipline != "AE"]
    pool=list(personal_pool(event))
    return sorted({
        *Registration.objects.filter(event=event, removed=False).exclude(status="退赛").exclude(unit="").values_list("unit", flat=True),
        *(p["unit"] for stage in team_stages for p in candidates(pool,stage)),
        *(member["owner"] for roster in event.teamroster_set.all() for member in roster.members),
    })


def one_discipline(event):
    return len({stage.discipline for stage in rounds(event)}) == 1


def context(stage):
    event = stage.event
    entry = OnlineEntry.objects.filter(event=event).first()
    config = CloudConnection.objects.filter(pk=1).first()
    ready = bool(entry and entry.enabled and not event.archived and entry.generation == entry.acknowledged
                 and entry.synced_at and timezone.now() - entry.synced_at < timedelta(seconds=20) and not entry.error)
    return dict(online_entry=entry, online_ready=ready, online_cloud=config, online_supported=one_discipline(event),
                online_units=[(unit, f"{config.endpoint}/live/entry/{entry.code}/{entry.grants[unit]}/"
                               if ready and config and unit in entry.grants else "", bool(entry and unit in entry.grants))
                              for unit in units(event)])


@staff_member_required
@require_POST
@transaction.atomic
def configure(request, pk):
    if not request.user.is_superuser:
        return HttpResponseForbidden()
    event = get_object_or_404(Event.objects.select_for_update(), pk=pk, archived=False)
    stage = get_object_or_404(Round, pk=request.POST.get("round"), event=event)
    url = f"/?page=starts&tab=online&round={stage.pk}"
    if not one_discipline(event):
        return HttpResponseBadRequest("请先将不同赛制拆分为独立比赛")
    entry, _ = OnlineEntry.objects.get_or_create(event=event, defaults={"operator": request.user})
    action = request.POST.get("op")
    unit = request.POST.get("unit")
    if action in ("grant", "revoke") and unit in units(event):
        if action == "grant":
            entry.grants[unit] = secrets.token_urlsafe(24)
        else:
            entry.grants.pop(unit, None)
    elif action in ("open", "close"):
        entry.enabled = action == "open"
    else:
        return HttpResponseForbidden()
    entry.operator = request.user
    entry.generation += 1
    entry.error = ""
    entry.save()
    return redirect(url)


@staff_member_required
@require_POST
@transaction.atomic
def upload_candidates(request, pk):
    if not request.user.is_superuser:
        return HttpResponseForbidden()
    stage = registration.lock_group(pk)
    if stage.event.meeting_id or stage.event.archived or stage.discipline not in SLOTS:
        return HttpResponseForbidden()
    source = SimpleNamespace(event=stage.event, event_id=stage.event_id, discipline="WEB", group=stage.group)
    try:
        with transaction.atomic():
            if "sheet" not in request.FILES:
                raise ValueError("请选择候选运动员名单")
            seen = set()
            for line, fields in registration.parse_file(request.FILES["sheet"], source):
                if not fields.get("bib") or fields.get("sex") not in SEX:
                    raise ValueError(f"第 {line} 行须填写性别和号码布")
                row = registration.matching_person(source, fields) or Registration(
                    event=stage.event, discipline="WEB", group=stage.group, code=uuid4().hex)
                if fields["bib"] in seen:
                    raise ValueError(f"第 {line} 行号码布在导入名单中重复")
                form = registration.AthleteForm(fields, r=source, instance=row)
                if not form.is_valid():
                    details = "；".join(message for messages in form.errors.values() for message in messages)
                    raise ValueError(f"第 {line} 行 {details}")
                picked = form.save(commit=False)
                picked.status = "已确认"
                picked.revision += 1
                picked.save()
                seen.add(fields["bib"])
    except (ValueError, BadZipFile, UnicodeError) as exc:
        return HttpResponseBadRequest(str(exc))
    return redirect(f"/?page=starts&tab=online&round={pk}")


def motion_rows(stage, roster):
    owners = {}
    team_names = {}
    if roster:
        for member in roster.members:
            if member["slot"] != "替补":
                key = member["team"] if stage.discipline == "AES" else member["athlete"]
                owners[key] = member["owner"]
                team_names[key] = member.get("team_name")
    declarations = {(d.registration_id, d.jump): d for d in Declaration.objects.filter(round=stage)}
    attempts = {(a.registration_id, a.jump): a for a in Attempt.objects.filter(round=stage, registration__isnull=False)}
    rows = []
    for row in registration.entries(stage).exclude(status="退赛").order_by("unit", "bib", "pk"):
        if stage.discipline != "AE" and row.code not in owners:
            continue
        for jump in range(1, stage.jumps + 1):
            d = declarations.get((row.pk, jump))
            a = attempts.get((row.pk, jump))
            value = d or a
            if stage.discipline == "AES":
                name = row.name.replace("、", " / ")
            else:
                name = row.name
            rows.append(dict(id=row.pk, bib=row.bib, name=name, unit=row.unit, owner=owners.get(row.code, row.unit),
                             team_name=team_names.get(row.code), jump=jump, sex=SEX.get(row.sex or registration.group_sex(stage), ""),
                             code=value.code if value else "", dd=str(value.dd) if value and value.dd is not None else "",
                             ramp=value.ramp if value else "", right=value.right_ramp if value else "",
                             revision=d.revision if d else 0,
                             closed=stage.phase == "完赛" or bool(a and (a.start_snapshot or a.started_at or a.status not in ("就绪", "收分中")))))
    return rows


def payload(entry, enabled):
    event = entry.event
    title = event.meeting.title if event.meeting_id else event.title
    grants = {digest(token): unit for unit, token in entry.grants.items()}
    data = dict(meeting=title, title=event.title, grants=grants, stages=[], dd={}, proposals={}, rosters={})
    if not enabled:
        return data
    data["dd"] = event_table(event)
    data["ramps"] = [row["section"] for row in kicker_initial(event.meeting.course) if len(row["section"]) <= 12] if event.meeting_id else []
    data["proposals"] = entry.proposals
    pool = list(personal_pool(event))
    groups = {}
    for stage in rounds(event):
        key = (stage.discipline, stage.group)
        if key not in groups:
            roster = teams.roster_for(stage)
            groups[key] = stage.pk, roster
            if stage.discipline in SLOTS:
                used = occupied(roster)
                data["rosters"][str(stage.pk)] = dict(
                    candidates=[{k: person[k] for k in ("id", "name", "unit", "gender", "bib")}
                                for person in candidates(pool, stage) if not is_occupied(person, used)],
                    members=[{**{k:v[k] for k in teams.KEYS}, "team_name":v.get("team_name")}
                             for v in roster.members] if roster else [], slots=SLOTS[stage.discipline],
                    named_teams=stage.discipline == "AET", team_names=stage.discipline == "AET",
                    locked=bool(roster and roster.locked) or Round.objects.filter(
                        event=event, group=stage.group, discipline=stage.discipline).exclude(phase="准备").exists())
        anchor, roster = groups[key]
        data["stages"].append(dict(id=stage.pk, anchor=anchor, group=stage.group, title=stage.name,
                                   discipline=stage.discipline, kind=FORMATS[stage.discipline], jumps=stage.jumps,
                                   rows=motion_rows(stage, roster)))
    return data


def occupied(roster):
    return roster.members if roster else []


def is_occupied(person, members):
    return any(m.get("pool_key",m["athlete"]) == person["athlete"] or
               (person["bib"] and all(m[key] == person[key] for key in ("name", "unit", "gender", "bib"))) for m in members)



def team_proposal(entry, stage, unit, data):
    roster = registration.roster_for_edit(stage)
    if roster.locked or Round.objects.filter(event=entry.event, discipline=stage.discipline,
                                             group=stage.group).exclude(phase="准备").exists():
        raise ValueError("本组报名已锁定")
    operation = data["op"]
    if operation == "propose":
        pool = {p["id"]: p for p in candidates(personal_pool(entry.event), stage)}
        picked = []
        for slot in SLOTS[stage.discipline]:
            if identity := data.get(slot):
                if identity not in pool:
                    raise ValueError("报名名单已变更，请刷新后选择")
                person = pool[identity]
                picked.append(dict(person, slot=slot if slot in ("1", "2", "3", "左", "右") else "替补"))
        owner = unit
    else:
        proposal = entry.proposals.get(data.get("proposal"))
        if not proposal or proposal["stage"] != stage.pk:
            raise ValueError("组队申请已变更，请刷新")
        owner, picked = proposal["owner"], proposal["members"]
    if operation in ("accept", "decline"):
        if unit not in proposal["invites"] or proposal["invites"][unit] != "待确认":
            raise ValueError("本单位没有待处理的邀请")
        proposal["invites"][unit] = "已同意" if operation == "accept" else "已拒绝"
        return
    if owner != unit:
        raise ValueError("仅报队单位可操作")
    if operation == "cancel":
        del entry.proposals[data["proposal"]]
        return
    if any(m["unit"] != unit and m["unit"] not in entry.grants for m in picked):
        raise ValueError("受邀单位尚未获得本场申报链接")
    already_entered = occupied(roster)
    if any(is_occupied(m, already_entered) for m in picked):
        raise ValueError("所选运动员已进入正式队伍")
    current = {p["id"] for p in candidates(personal_pool(entry.event), stage)}
    if any(p["id"] not in current for p in picked):
        raise ValueError("报名名单已变更，请重新选人")
    if not picked:
        raise ValueError("请先选择正选队员")
    if stage.discipline == "AET":
        team_name=(data if operation=="propose" else proposal).get("team_name","").strip()
        pending=registration.check_team_name(stage,owner,team_name,roster.members,entry.proposals,
                                             confirming=data["proposal"] if operation=="confirm" else None)
        reserved = {m["athlete"] for p in pending for m in p["members"]}
        if any(p["athlete"] in reserved for p in picked):
            raise ValueError("所选运动员已在本单位另一支待确认队伍中")
        # The roster needs a stable grouping key before the administrator assigns bibs.
        team = "待编-" + uuid4().hex[:14]
        members = [dict(p, team=team, team_name=team_name, owner=owner, bib="") for p in picked]
    else:
        team = "待编-" + uuid4().hex[:14]
        members = [dict(p, team=team, owner=owner, bib="") for p in picked]
    from .meeting_athletes import validate_team
    fields = (*teams.KEYS, "team_name") if stage.discipline == "AET" else teams.KEYS
    combined = roster.members + [{k: m[k] for k in fields} for m in members]
    validate_team(stage, combined)
    invites = {p["unit"]: "待确认" for p in picked if p["unit"] != owner}
    if operation == "propose" and invites and stage.discipline == "AET":
        entry.proposals[data["id"]] = dict(stage=stage.pk, owner=owner, team_name=team_name, members=picked, invites=invites)
        return
    if operation == "confirm" and any(value != "已同意" for value in proposal["invites"].values()):
        raise ValueError("请等待各受邀单位同意")
    registration.save_members(stage, roster, combined, entry.operator)
    if operation == "confirm":
        del entry.proposals[data["proposal"]]


def apply_operation(entry, command):
    if not entry.enabled or entry.event.archived or not one_discipline(entry.event):
        raise ValueError("本场比赛已停止公网申报")
    if command["generation"] != entry.generation:
        raise ValueError("本场链接权限已变更，请刷新后重新提交")
    unit = next((name for name, token in entry.grants.items() if digest(token) == command["grant"]), None)
    if not unit:
        raise ValueError("本单位申报权限已撤销")
    data = command["fields"]
    stage = Round.objects.filter(event=entry.event, pk=int(data["stage"])).first()
    if not stage:
        raise ValueError("轮次不属于本场比赛")
    if data["op"] != "motion":
        if data["op"] not in ("propose", "accept", "decline", "confirm", "cancel") or stage.discipline not in SLOTS:
            raise ValueError("本场比赛不能提交该操作")
        anchor = Round.objects.filter(event=entry.event, group=stage.group, discipline=stage.discipline).order_by("pk").first()
        if anchor.pk != stage.pk:
            raise ValueError("请使用本组报名入口")
        team_proposal(entry, stage, unit, dict(data, id=command["id"]))
        entry.save(update_fields=["proposals"])
        return
    jump = int(data["jump"])
    if stage.phase == "完赛" or not 1 <= jump <= stage.jumps:
        raise ValueError("本轮次已结束或跳次无效")
    row = registration.entries(stage).select_for_update().exclude(status="退赛").filter(pk=int(data["row"])).first()
    roster = teams.roster_for(stage)
    if stage.discipline == "AE":
        allowed = bool(row and row.unit == unit)
    else:
        allowed = bool(row and roster and any(
            m["slot"] != "替补" and (m["team"] if stage.discipline == "AES" else m["athlete"]) == row.code
            and (m["owner"] == unit or stage.discipline == "AET" and m["unit"] == unit)
            for m in roster.members))
    if not allowed:
        raise ValueError("本单位无权申报该运动员")
    if stage.discipline == "AES" and not data.get("right_ramp"):
        raise ValueError("请填写右侧台号")
    if not data.get("ramp") or data["code"] not in event_table(entry.event):
        raise ValueError("请核对动作代码和台号")
    data = dict(data, dd_mode="keep", dd_category=SEX.get(row.sex or registration.group_sex(stage), ""))
    save_declaration(row, stage, jump, data, entry.operator)


@transaction.atomic
def apply(entry_id, command):
    event = Event.objects.select_for_update().get(onlineentry__pk=entry_id)
    entry = OnlineEntry.objects.select_for_update().get(pk=entry_id)
    entry.event = event
    if OnlineEntryReceipt.objects.filter(operation=command["id"]).exists():
        return
    try:
        with transaction.atomic():
            apply_operation(entry, command)
    except (ValueError, KeyError, ValidationError) as exc:
        error = str(exc)[:240] if isinstance(exc, (ValueError, ValidationError)) else "提交缺少必填数据"
    else:
        error = ""
    OnlineEntryReceipt.objects.create(entry=entry, operation=command["id"], error=error)


def exchange(config, entry):
    enabled = entry.enabled and not entry.event.archived and one_discipline(entry.event)
    delivered = list(OnlineEntryReceipt.objects.filter(entry=entry, acknowledged=False).order_by("pk")[:100])
    reply = cloud_publish.call(config, f"/live/api/entry/{entry.code}/exchange/", dict(
        generation=entry.generation, enabled=enabled, payload=payload(entry, enabled),
        receipts={str(r.operation): r.error for r in delivered}))
    if reply.get("generation") != entry.generation:
        raise ValueError("服务器没有确认本场申报状态")
    OnlineEntryReceipt.objects.filter(pk__in=[r.pk for r in delivered]).update(acknowledged=True)

    OnlineEntry.objects.filter(pk=entry.pk, generation=entry.generation).update(
        acknowledged=entry.generation, synced_at=timezone.now(), error="")
    return reply["queue"]


def sync(config, entry):
    for batch in range(2):
        queue = exchange(config, entry)
        if not queue:
            return
        for command in queue:
            apply(entry.pk, command)
        if batch == 0:
            entry.refresh_from_db()



def sync_once():
    config = CloudConnection.objects.filter(pk=1).first()
    if not config or not config.endpoint or not config.token:
        return
    for entry in OnlineEntry.objects.select_related("event__meeting").exclude(enabled=False, synced_at__isnull=True, generation=0):
        if not entry.enabled and entry.generation == entry.acknowledged and not OnlineEntryReceipt.objects.filter(
                entry=entry, acknowledged=False).exists():
            continue
        try:
            sync(config, entry)
        except (ValueError, KeyError) as exc:
            error = "云端需升级至 v1.12.0" if str(exc) == "服务器返回 HTTP 404" else str(exc)[:240]
            OnlineEntry.objects.filter(pk=entry.pk).update(error=error)
            if error != entry.error:
                logger.warning("Public entry %s: %s", entry.pk, error)
