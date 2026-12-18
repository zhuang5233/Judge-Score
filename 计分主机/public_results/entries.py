"""Cloud queue for the competition-specific public entry links."""
import asyncio
from collections import defaultdict
from asgiref.sync import async_to_sync, sync_to_async
import hashlib
import json
import uuid
from datetime import timedelta
from urllib.parse import urlencode

from django.db import transaction
from django.http import Http404, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .models import EntryCatalog, EntrySubmission
from .views import authorized, reply


LEASE = timedelta(seconds=20)
FIELDS = {
    "motion": ("row", "jump", "revision", "code", "ramp", "right_ramp"),
    "propose": ("unit_team", "1", "2", "3", "女替补", "男替补", "左", "右", "替补"),
    "accept": ("proposal",), "decline": ("proposal",), "confirm": ("proposal", "unit_team"), "cancel": ("proposal",),
}


@require_GET
def available(request):
    return reply({"entries": True, "mixed_unit_teams": True, "team_names": True, "named_teams": True, "entry_sse": True, "graphics_sse": True, "graphics_units": True})


# The single ASGI worker owns the subscriptions. SQLite remains authoritative.
listeners = defaultdict(set)


async def notify(keys):
    for key in keys:
        for event in listeners.get(key, ()):
            event.set()


def stream_response(key, read):
    async def stream():
        changed = asyncio.Event()
        listeners[key].add(changed)
        try:
            while True:
                changed.clear()
                try:
                    packet = await sync_to_async(read)()
                except Http404:
                    yield 'data: {"state":"error","label":"申报链接已变更，请刷新页面"}\n\n'
                    return
                if packet:
                    yield f"data: {packet}\n\n"
                    if key != "venue":
                        return
                else:
                    yield ": keepalive\n\n"
                try:
                    await asyncio.wait_for(changed.wait(), timeout=5)
                except TimeoutError:
                    pass
        finally:
            listeners[key].discard(changed)
            if not listeners[key]:
                del listeners[key]

    response = StreamingHttpResponse(stream(), content_type="text/event-stream")
    response["Cache-Control"] = "no-store"
    response["X-Accel-Buffering"] = "no"
    return deliver(response)


@require_GET
def entry_events(request):
    if not authorized(request):
        return reply({"error": "连接密钥无效"}, 401)
    return stream_response("venue", lambda: "pending" if EntrySubmission.objects.filter(applied=False).exists() else None)


@require_POST
@transaction.atomic
def exchange(request, code):
    if not authorized(request):
        return reply({"error": "连接密钥无效"}, 401)
    try:
        data = json.loads(request.body)
    except ValueError:
        return reply({"error": "无效申报数据"}, 400)
    if (not isinstance(data, dict) or type(data.get("generation")) is not int or data["generation"] < 1
            or type(data.get("enabled")) is not bool or not isinstance(data.get("payload"), dict)
            or not isinstance(data.get("receipts"), dict)):
        return reply({"error": "无效申报版本"}, 400)
    catalog = EntryCatalog.objects.filter(pk=code).first()
    if catalog and data["generation"] < catalog.generation:
        return reply({"error": "云端申报版本较新"}, 409)
    if catalog and data["generation"] == catalog.generation and catalog.enabled != data["enabled"] and data["enabled"]:
        return reply({"error": "本场申报已关闭"}, 409)
    if catalog and (catalog.generation, catalog.enabled, catalog.payload) == (
            data["generation"], data["enabled"], data["payload"]):
        EntryCatalog.objects.filter(pk=code).update(synced_at=timezone.now())
    else:
        catalog, _ = EntryCatalog.objects.update_or_create(pk=code, defaults=dict(
            generation=data["generation"], enabled=data["enabled"], payload=data["payload"], synced_at=timezone.now()))
    for operation, error in data["receipts"].items():
        EntrySubmission.objects.filter(pk=operation, catalog=catalog, applied=False).update(applied=True, error=error)
    if data["receipts"]:
        transaction.on_commit(lambda: async_to_sync(notify)(data["receipts"]))
    queue = [
        dict(id=str(row.pk), generation=row.generation, grant=row.grant, fields=row.fields)
        for row in EntrySubmission.objects.filter(catalog=catalog, applied=False).order_by("created", "pk")[:24]
    ]
    return reply({"generation": catalog.generation, "queue": queue})


def permitted(code, token):
    if len(token) != 32:
        raise Http404
    catalog = get_object_or_404(EntryCatalog, pk=code)
    hashed = hashlib.sha256(token.encode()).hexdigest()
    unit = catalog.payload["grants"].get(hashed)
    if not unit:
        raise Http404
    return catalog, hashed, unit


def open_for_entry(catalog):
    return catalog.enabled and timezone.now() - catalog.synced_at < LEASE


def deliver(response):
    response["Referrer-Policy"] = "no-referrer"
    response["X-Frame-Options"] = "DENY"
    return response


def receipt_dict(row):
    if not row.applied:
        return {"state": "pending", "label": "云端已收 · 等待现场接收"}
    if row.error:
        return {"state": "error", "label": row.error}
    return {"state": "done", "label": "现场已接收"}


@never_cache
@require_GET
def receipt(request, code, token, operation):
    return deliver(JsonResponse(receipt_data(code, token, operation)))


def receipt_data(code, token, operation):
    catalog, hashed, unit = permitted(code, token)
    row = get_object_or_404(EntrySubmission, pk=operation, catalog=catalog, grant=hashed)
    result = receipt_dict(row)
    fields = row.fields
    if row.applied and fields["op"] == "motion" and row.generation == catalog.generation:
        stage = next((s for s in catalog.payload["stages"] if str(s["id"]) == fields["stage"]), None)
        if stage:
            for item in stage["rows"]:
                if (str(item["id"]) == fields["row"] and str(item["jump"]) == fields["jump"]
                        and unit in (item["owner"], item["unit"])):
                    result["motion"] = {k: item[k] for k in ("id", "revision", "code", "dd", "ramp", "right", "closed")}
                    break
    return result


@require_GET
def receipt_events(request, code, token, operation):
    receipt_data(code, token, operation)

    def read():
        result = receipt_data(code, token, operation)
        if result["state"] != "pending":
            return json.dumps(result)
    return stream_response(str(operation), read)


@never_cache
@require_GET
def state(request, code, token):
    catalog, _, _ = permitted(code, token)
    opened = open_for_entry(catalog)
    label = "申报开放" if opened else "现场暂未连接" if catalog.enabled else "本场申报已关闭"
    return deliver(JsonResponse({"opened": opened, "label": label, "generation": catalog.generation}))


def submission(request, catalog, hashed, url, unit):
    try:
        operation = uuid.UUID(request.POST["operation"])
        op = request.POST["op"]
        fields = {key: request.POST.get(key, "").strip() for key in FIELDS[op]}
        fields.update(op=op, stage=request.POST["stage"])
    except (KeyError, ValueError):
        return JsonResponse({"label": "提交缺少必填数据"}, status=400)
    stage = next((s for s in catalog.payload["stages"] if str(s["id"]) == fields["stage"]), None)
    if (stage is None or request.POST.get("generation") != str(catalog.generation)
            or any(len(value) > 100 for value in fields.values())):
        return JsonResponse({"label": "比赛或轮次已更新，请刷新页面"}, status=409)
    if op == "motion":
        row = next((r for r in stage["rows"] if str(r["id"]) == fields["row"] and str(r["jump"]) == fields["jump"]), None)
        if not row or unit not in (row["owner"], row["unit"]) or row["closed"]:
            return JsonResponse({"label": "本单位无权申报该跳或本跳已锁定"}, status=403)
        if fields["code"] not in catalog.payload["dd"] or not fields["ramp"] or (stage["discipline"] == "AES" and not fields["right_ramp"]):
            return JsonResponse({"label": "请核对动作代码和台号"}, status=400)
    elif stage["discipline"] == "AE":
        return JsonResponse({"label": "个人赛只开放动作申报"}, status=403)
    elif op == "propose" and stage["discipline"] == "AET":
        roster=catalog.payload["rosters"][str(stage["anchor"])]
        named=roster.get("named_teams")
        if not named and not roster.get("unit_teams"):
            return JsonResponse({"label": "请联系管理员更新现场申报服务"}, status=409)
        if named or roster.get("team_names"):
            name=request.POST.get("team_name","").strip()
            if (named and not name) or len(name)>100 or not name.isprintable():
                return JsonResponse({"label":"请填写参赛队名称，最多 100 字"},status=400)
            if name:fields["team_name"]=name
        if named:
            del fields["unit_team"]
        elif fields["unit_team"] not in ("1","2"):
            return JsonResponse({"label": "请选择单位队别"}, status=400)
    elif op=="confirm" and catalog.payload["rosters"][str(stage["anchor"])].get("named_teams"):
        del fields["unit_team"]
    existing = EntrySubmission.objects.filter(pk=operation).first()
    if existing and (existing.catalog_id != catalog.pk or existing.grant != hashed or existing.fields != fields):
        return JsonResponse({"label": "提交编号已使用，请刷新页面"}, status=409)
    if existing is None and EntrySubmission.objects.filter(catalog=catalog, grant=hashed, applied=False).count() >= 24:
        return JsonResponse({"label": "待接收申报较多，现场接收后可继续提交"}, status=429)
    row, _ = EntrySubmission.objects.get_or_create(pk=operation, defaults=dict(
        catalog=catalog, grant=hashed, generation=catalog.generation, fields=fields))
    if not row.applied:
        transaction.on_commit(lambda: async_to_sync(notify)(["venue"]))
    tab = request.POST.get("tab", "motion")
    if op == "propose" and stage["discipline"] == "AET":
        selected = {fields[key] for key in ("1","2","3","男替补","女替补")}
        if any(person["unit"] != unit and person["id"] in selected
               for person in catalog.payload["rosters"][str(stage["anchor"])]["candidates"]):
            tab = "invites"
    query = urlencode(dict(stage=fields["stage"], jump=request.POST.get("jump", 1), tab=tab, receipt=operation))
    if request.headers.get("Accept") == "application/json":
        return JsonResponse(dict(receipt_dict(row), receipt=f"{url}receipt/{operation}/", next=f"{url}?{query}"), status=202)
    return redirect(f"{url}?{query}")


def page_context(request, catalog, unit, hashed):
    data = catalog.payload
    stages = data["stages"]
    default = next((s for s in stages if any(unit in (r["owner"], r["unit"]) for r in s["rows"])), stages[0])
    stage = next((s for s in stages if str(s["id"]) == request.GET.get("stage")), default)
    tab = request.GET.get("tab", "motion" if stage["discipline"] == "AE" else "roster")
    if tab not in ("motion", "roster", "invites") or stage["discipline"] == "AE":
        tab = "motion"
    jump = next((j for j in range(1, stage["jumps"] + 1) if str(j) == request.GET.get("jump")), 1)
    roster = data["rosters"].get(str(stage["anchor"]))
    named=roster and roster.get("named_teams")
    official = {}
    if roster:
        for member in roster["members"]:
            if member["owner"] == unit or (stage["discipline"] == "AET" and member["unit"] == unit):
                official.setdefault(member["team"], []).append(member)
    proposals = {key: proposal for key, proposal in data["proposals"].items()
                 if proposal["stage"] == stage["anchor"] and (proposal["owner"] == unit or unit in proposal["invites"])}
    labels = {"1":"一队","2":"二队"}
    occupied = []
    reserved = set()
    teams = []
    for number, members in official.items():
        first = members[0]
        label = first.get("unit_team")
        if first["owner"] == unit:
            occupied.append(label)
        teams.append(dict(number=number if first["bib"] else None, members=members,
                          owner=first["owner"], team_name=first.get("team_name"), label=labels.get(label), order=label or "3"))
    if stage["discipline"] == "AET":
        teams.sort(key=lambda team:(team["owner"],team["team_name"] or team["owner"] if named else team["order"]))
    invitations = []
    for key, proposal in proposals.items():
        own = proposal["owner"] == unit
        label = proposal.get("unit_team")
        active = "已拒绝" not in proposal["invites"].values()
        if own and active:
            occupied.append(label)
            reserved.update(p["id"] for p in proposal["members"])
        invitations.append(dict(id=key, owner=proposal["owner"], team_name=proposal.get("team_name"), own=own, label=labels.get(label), active=active, members=[
            dict(person, state=proposal["invites"].get(person["unit"], "本单位"))
            for person in proposal["members"] if own or person["unit"] == unit
        ], ready=all(value == "已同意" for value in proposal["invites"].values()),
            pending=proposal["invites"].get(unit) == "待确认"))
    available = [(k,v) for k,v in labels.items() if k not in occupied]
    result = None
    if request.GET.get("receipt"):
        try:
            key = uuid.UUID(request.GET["receipt"])
        except ValueError:
            raise Http404 from None
        item = EntrySubmission.objects.filter(catalog=catalog, grant=hashed, pk=key).first()
        if item:
            result = dict(receipt_dict(item), id=key)
    return dict(stage=stage, stages=stages, tab=tab, jump=jump, jumps=range(1, stage["jumps"] + 1),
                operation=uuid.uuid4(), result=result, invitations=invitations, official=teams, unit_teams=available, full=len(occupied)>=2,
                pending=[p for p in invitations if p["own"] and p["active"]],
                named_teams=named, team_names=roster and roster.get("team_names"), pairs=stage["discipline"] == "AES", dd=data["dd"], ramps=data.get("ramps", []),
                candidates=[p for p in roster["candidates"] if p["id"] not in reserved and (p["unit"] == unit or (
                    stage["discipline"] == "AET" and p["unit"] in data["grants"].values()))] if roster else [],
                slots=roster["slots"] if roster else (), locked=roster and roster["locked"],
                rows=[row for row in stage["rows"] if row["jump"] == jump and unit in (row["owner"], row["unit"])])


@never_cache
@csrf_protect
@require_http_methods(["GET", "POST"])
def portal(request, code, token):
    url = request.path
    if request.method == "POST":
        with transaction.atomic():
            catalog, hashed, unit = permitted(code, token)
            if not open_for_entry(catalog):
                return deliver(JsonResponse({"label": "本场申报已关闭或现场暂未连接"}, status=409))
            return deliver(submission(request, catalog, hashed, url, unit))
    catalog, hashed, unit = permitted(code, token)
    opened = open_for_entry(catalog)
    context = dict(meeting=catalog.payload["meeting"], title=catalog.payload["title"], unit=unit,
                   opened=opened, enabled=catalog.enabled, generation=catalog.generation)
    if opened:
        context.update(page_context(request, catalog, unit, hashed))
    return deliver(render(request, "public_results/entry.html", context))
