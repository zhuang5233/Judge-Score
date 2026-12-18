import json
import logging
import ssl
from urllib.error import HTTPError,URLError
from urllib.parse import urlsplit
from urllib.request import Request,build_opener,ProxyHandler,HTTPRedirectHandler,HTTPSHandler
from django.contrib.admin.views.decorators import staff_member_required
from django.db import connection,transaction
from django.http import HttpResponse,JsonResponse
from django.shortcuts import get_object_or_404,redirect
from django.utils import timezone
from django.template.loader import render_to_string
from django.views.decorators.http import require_POST
from .models import CloudConnection,Event,PublicFeed
from .public_snapshot import snapshot

logger=logging.getLogger(__name__)
UPDATE_CHANNEL="yiwei_public_update"


def notify_publisher():
    # PostgreSQL delivers this notification only after the surrounding transaction commits.
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_notify(%s, '')",[UPDATE_CHANNEL])


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):return None


def endpoint(value):
    url=urlsplit(value.rstrip("/"))
    if url.scheme!="https" and not (url.scheme=="http" and url.hostname in ("localhost","127.0.0.1")):
        raise ValueError("服务器地址必须使用 HTTPS")
    if not url.hostname or url.username or url.password or url.query or url.fragment or url.path not in ("","/live"):
        raise ValueError("请填写服务器域名，例如 https://snowbaby-sports.online")
    return url.scheme+"://"+url.netloc


def call(config,path,body):
    request=Request(config.endpoint+path,data=json.dumps(body,ensure_ascii=False).encode(),
                    headers={"Content-Type":"application/json","Authorization":"Bearer "+config.token},method="POST")
    opener=build_opener(ProxyHandler({}),NoRedirect(),HTTPSHandler(context=ssl.create_default_context()))
    try:
        with opener.open(request,timeout=4) as response:value=json.loads(response.read(65536))
    except HTTPError as exc:
        if exc.code==401:raise ValueError("服务器密钥不正确") from exc
        if exc.code==409:raise ValueError("云端版本较新，请核对是否同时启动了另一台发布主机") from exc
        raise ValueError(f"服务器返回 HTTP {exc.code}") from exc
    except (URLError,TimeoutError,OSError) as exc:
        raise ValueError("服务器连接中断，成绩保留在本机并等待重传") from exc
    if not isinstance(value,dict) or value.get("service")!="yiwei-public-1":raise ValueError("该地址不是一苇公网成绩服务")
    return value


def scope(event):
    return {"meeting_id":event.meeting_id} if event.meeting_id else {"event_id":event.pk}


def audience_url(config,feed):
    if not config or not config.endpoint or not feed or not feed.synced_at or not feed.acknowledged:return ""
    return config.endpoint+"/live/"+feed.code+"/"


def status(feed,config):
    if not config or not config.endpoint:return "未配置服务器"
    if feed is None:return "尚未开启发布"
    if feed.error:return "连接中断，等待重传"
    if feed.revision>feed.acknowledged:return "正在同步"
    if not feed.enabled:return "已停止发布" if feed.synced_at else "尚未开启发布"
    if not feed.synced_at:return "等待首次同步"
    if (timezone.now()-feed.synced_at).total_seconds()>30:return "同步中断，等待重连"
    return "已同步"


@staff_member_required
@require_POST
@transaction.atomic
def configure(request):
    if not request.user.is_superuser:return HttpResponse(status=403)
    config,_=CloudConnection.objects.select_for_update().get_or_create(pk=1)
    try:
        address=endpoint(request.POST["endpoint"])
        token=request.POST.get("token","").strip() or config.token
        if len(token)<32 or len(token)>256 or any(ord(c)<33 or ord(c)>126 for c in token):raise ValueError("请填写部署时生成的连接密钥")
    except (ValueError,KeyError) as exc:return HttpResponse(str(exc),status=400)
    changed=address!=config.endpoint or token!=config.token
    config.endpoint=address;config.token=token
    if changed:config.checked_at=None;config.error=""
    config.save()
    if changed:
        PublicFeed.objects.update(acknowledged=0,synced_at=None,error="")
        notify_publisher()
    return redirect("/?page=network&round="+request.POST["round"])


@staff_member_required
@require_POST
def check(request):
    if not request.user.is_superuser:return HttpResponse(status=403)
    config=get_object_or_404(CloudConnection,pk=1)
    try:
        call(config,"/live/api/check/",{})
    except (ValueError,json.JSONDecodeError) as exc:
        config.error=str(exc)[:240];config.checked_at=None;config.save(update_fields=["error","checked_at"])
        return JsonResponse({"ok":False,"message":config.error},status=502)
    config.checked_at=timezone.now();config.error="";config.save(update_fields=["checked_at","error"])
    return JsonResponse({"ok":True,"message":"服务器已连接，上传权限有效"})


@staff_member_required
@require_POST
@transaction.atomic
def toggle(request,pk):
    if not request.user.is_superuser:return HttpResponse(status=403)
    event=get_object_or_404(Event,pk=pk)
    config=CloudConnection.objects.filter(pk=1).first()
    if not config or not config.endpoint:return HttpResponse("请先保存服务器地址和密钥",status=409)
    feed,_=PublicFeed.objects.select_for_update().get_or_create(**scope(event))
    op=request.POST.get("op")
    if op not in ("start","stop"):return HttpResponse("发布操作无效",status=400)
    feed.enabled=op=="start"
    if not feed.enabled and feed.payload:feed.payload={**feed.payload,"publishing":False}
    feed.revision+=1;feed.error="";feed.save()
    notify_publisher()
    return redirect("/?page=network&round="+request.POST["round"])


@staff_member_required
def state(request,pk):
    if not request.user.is_superuser:return HttpResponse(status=403)
    event=get_object_or_404(Event,pk=pk)
    config=CloudConnection.objects.filter(pk=1).first();feed=PublicFeed.objects.filter(**scope(event)).first()
    url=audience_url(config,feed)
    return JsonResponse(dict(status=status(feed,config),error=feed.error if feed else "",revision=feed.revision if feed else 0,
                             acknowledged=feed.acknowledged if feed else 0,synced_at=feed.synced_at.isoformat() if feed and feed.synced_at else None,
                             checked_at=config.checked_at.isoformat() if config and config.checked_at else None,connection_error=config.error if config else "",
                             public_url=url,entry_html=render_to_string("competition/parts/cloud_entry.html",{"public_url":url})))


_graphics_servers=set()


def sync_feed(pk,config,force=False):
    current=PublicFeed.objects.get(pk=pk)
    extended=config.endpoint in _graphics_servers or bool(current.payload and any('starts' in s for s in current.payload['rounds']))
    value=snapshot(current,extended) if current.enabled else None
    with transaction.atomic():
        feed=PublicFeed.objects.select_for_update().get(pk=pk)
        if feed.enabled and value is not None:
            if value!=feed.payload:
                feed.payload=value;feed.revision+=1;feed.save(update_fields=["payload","revision","updated"])
        if not feed.payload:return
        heartbeat=feed.enabled and (not feed.synced_at or (timezone.now()-feed.synced_at).total_seconds()>=10)
        if not force and feed.acknowledged==feed.revision and not heartbeat:return
        sent_revision=feed.revision;sent_payload=feed.payload
        feed.attempted_at=timezone.now();feed.save(update_fields=["attempted_at"])
    reply=call(config,"/live/api/feeds/"+feed.code+"/",{"revision":sent_revision,"payload":sent_payload})
    if reply.get("revision")!=sent_revision:raise ValueError("服务器未确认本次成绩版本")
    if reply.get("graphics"):
        _graphics_servers.add(config.endpoint)
    # A newer local publication created during upload must remain pending.
    with transaction.atomic():
        current=CloudConnection.objects.select_for_update().get(pk=config.pk)
        if current.endpoint!=config.endpoint or current.token!=config.token:return
        PublicFeed.objects.filter(pk=pk).update(acknowledged=sent_revision,synced_at=timezone.now(),error="")
        CloudConnection.objects.filter(pk=config.pk).update(checked_at=timezone.now(),error="")


def sync_once():
    config=CloudConnection.objects.filter(pk=1).first()
    if not config or not config.endpoint:return
    for feed in PublicFeed.objects.all():
        if not feed.enabled and feed.revision==feed.acknowledged:continue
        try:sync_feed(feed.pk,config)
        except (ValueError,json.JSONDecodeError) as exc:
            PublicFeed.objects.filter(pk=feed.pk).update(error=str(exc)[:240])
            logger.warning("Public feed %s: %s",feed.pk,exc)
        except Exception:
            # Keep other competitions publishing even if one snapshot cannot be built.
            logger.exception("Public feed %s failed; retaining the last acknowledgement",feed.pk)
            PublicFeed.objects.filter(pk=feed.pk).update(error="本场公网发布失败，正在重试")


@staff_member_required
@require_POST
def graphics(request,pk):
    if not request.user.is_superuser:
        return HttpResponse(status=403)
    event=get_object_or_404(Event,pk=pk)
    config=CloudConnection.objects.filter(pk=1).first()
    feed=PublicFeed.objects.filter(**scope(event)).first()
    if not audience_url(config,feed):
        return JsonResponse({"error":"请先完成赛事同步"},status=409)
    try:
        result=call(config,f"/live/api/graphics/{feed.code}/",{"op":request.POST["op"]})
    except (ValueError,KeyError) as exc:
        message="请先升级云端至 v1.13.0" if "404" in str(exc) else str(exc)
        return JsonResponse({"error":message},status=502)
    links={role:config.endpoint+result[role] for role in ("director","output") if result["enabled"]}
    return JsonResponse(links,headers={"Cache-Control":"no-store"})
