import asyncio
import hmac
import json
from collections import defaultdict
from datetime import datetime
from types import SimpleNamespace
from asgiref.sync import sync_to_async
from django.conf import settings
from django.db import transaction
from django.http import HttpResponse,JsonResponse,StreamingHttpResponse
from django.shortcuts import get_object_or_404,render
from django.utils import timezone
from django.views.decorators.http import require_GET,require_POST
from .models import Feed
from .protocol import validate,valid_code

# The public ASGI service runs one worker. Each stream subscribes on its event loop.
subscribers=defaultdict(set)


def reply(value,status=200):
    response=JsonResponse({"service":"yiwei-public-1",**value},status=status)
    response["Cache-Control"]="no-store"
    return response


def authorized(request):
    return hmac.compare_digest(request.headers.get("Authorization","").encode(),("Bearer "+settings.INGEST_TOKEN).encode())


@require_POST
def check(request):
    if not authorized(request):return reply({"error":"连接密钥无效"},401)
    return reply({"ok":True})


@require_POST
async def ingest(request,code):
    if not authorized(request):return reply({"error":"连接密钥无效"},401)
    if not valid_code(code):return reply({"error":"赛事地址无效"},400)
    if request.content_type!="application/json":return reply({"error":"请发送 JSON"},415)
    if len(request.body)>8*1024*1024:return reply({"error":"成绩数据过大"},413)
    try:
        body=json.loads(request.body)
        if not isinstance(body,dict) or set(body)!={"revision","payload"} or type(body["revision"]) is not int or body["revision"]<1:raise ValueError("成绩版本无效")
        validate(body["payload"])
    except (ValueError,TypeError,KeyError) as exc:return reply({"error":str(exc)},400)
    response=await sync_to_async(save_feed)(code,body)
    if response.status_code==200:
        for signal in subscribers.get(code,()):
            signal.set()
    return response


def save_feed(code,body):
    with transaction.atomic():
        feed=Feed.objects.filter(code=code).first()
        if feed and (body["revision"]<feed.revision or body["revision"]==feed.revision and body["payload"]!=feed.payload):
            return reply({"error":"成绩版本已更新","revision":feed.revision},409)
        feed,_=Feed.objects.update_or_create(code=code,defaults={"revision":body["revision"],"payload":body["payload"]})
    return reply({"revision":feed.revision,"graphics":True})


def feed_context(feed,requested):
    payload=feed.payload
    stages=payload["rounds"]
    if requested and requested not in {r["id"] for r in stages}:raise ValueError("本赛事没有该轮次")
    selected=requested or payload["live_round"] or (stages[0]["id"] if stages else None)
    stage=next((r for r in stages if r["id"]==selected),None)
    context=dict(feed=feed,payload=payload,stages=stages,requested=requested,selected=selected,
                 stale=(timezone.now()-feed.received_at).total_seconds()>30)
    if stage:
        current=stage["current"]
        last=next((r for r in stage["rows"] if r["id"]==stage["published_id"]),None)
        key=last["team"] if last and stage["discipline"]=="AET" else last["bib"] if last else None
        rank=next((r["rank"] for r in stage["standings"] if r["bib"]==key),None)
        context.update(selection=SimpleNamespace(group=stage["group"],name=stage["name"],phase=stage["phase"],weather="",wind_direction="",wind_speed=None),
                       edition=dict(version=stage["version"],created=datetime.fromisoformat(stage["published_at"])) if stage["published_at"] else None,
                       identity=current,current_identity=current,upcoming=stage["upcoming"],last=last,last_rank=rank,published_key=key,
                       standings=stage["standings"],published_cards=[])
        context["jump_results"]=stage["rows"]
    return context


@require_GET
def board(request,code):
    feed=get_object_or_404(Feed,code=code)
    try:context=feed_context(feed,request.GET.get("round"))
    except ValueError as exc:return HttpResponse(str(exc),status=404)
    response=render(request,"public_results/fragment.html" if request.GET.get("fragment")=="1" else "public_results/board.html",context)
    response["Cache-Control"]="no-store"
    response["Content-Security-Policy"]="default-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    return response


@require_GET
def data(request,code):
    feed=get_object_or_404(Feed,code=code)
    for stage in feed.payload["rounds"]:
        for key in ("starts","qualified","overall"):
            stage.pop(key,None)
    return reply({"revision":feed.revision,"received_at":feed.received_at.isoformat(),"payload":feed.payload})


def stamp(code):
    feed=Feed.objects.get(code=code)
    return dict(revision=feed.revision,received_at=feed.received_at.isoformat(),publishing=feed.payload["publishing"])


@require_GET
def events(request,code):
    get_object_or_404(Feed,code=code)
    async def stream():
        changed=asyncio.Event()
        viewers=subscribers[code]
        viewers.add(changed)
        previous=None
        try:
            while True:
                changed.clear()
                packet=await sync_to_async(stamp,thread_sensitive=True)(code)
                text=json.dumps(packet)
                yield ("data: "+text+"\n\n") if text!=previous else ": keepalive\n\n"
                previous=text
                try:
                    await asyncio.wait_for(changed.wait(),timeout=15)
                except TimeoutError:
                    pass
        finally:
            viewers.remove(changed)
            if not viewers:
                del subscribers[code]
    response=StreamingHttpResponse(stream(),content_type="text/event-stream")
    response["Cache-Control"]="no-store";response["X-Accel-Buffering"]="no"
    return response
