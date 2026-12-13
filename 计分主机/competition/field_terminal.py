"""Browser entry points on the local field listener."""
import asyncio
import http.client
from time import monotonic
from urllib.parse import urlencode

from asgiref.sync import sync_to_async
from django.conf import settings
from django.http import Http404, HttpResponse, HttpResponseForbidden, JsonResponse, StreamingHttpResponse
from django.middleware.csrf import get_token
from django.shortcuts import redirect
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .models import Device, Round
from .pairing import scoped_rounds
from .views import desk,role
from .printing import secretary_device,station


def bound(user):
    return (user.is_authenticated and user.is_active and user.is_staff and not user.is_superuser
            and Device.objects.filter(account=user,account__is_active=True,event__archived=False,paired=True).exists())


def home(request):
    if secretary_device(request.user): return station(request)
    if "page" in request.GET: raise Http404
    if not bound(request.user): return redirect("/join/")
    return desk(request)


@never_cache
@require_GET
def session_state(request):
    if not bound(request.user):
        return JsonResponse({"error":"岗位绑定已失效，请重新进入岗位"},status=401)
    return JsonResponse({"operator":request.user.pk,"csrf":get_token(request)})


@csrf_exempt
@xframe_options_sameorigin
def replay(request,resource=""):
    # Only the named viewer resources can reach the loopback OBS service.
    user=request.user
    if not bound(user) or role(user) not in ("裁判长", *(f"J{i}" for i in range(1,8))): return HttpResponseForbidden()
    whep=resource.startswith("scoring-replay/whep")
    if request.method not in (("POST","PATCH","OPTIONS","DELETE") if whep else ("GET","HEAD")):
        return HttpResponse(status=405)
    if whep and request.method!="OPTIONS" and request.headers.get("Origin")!=f"{request.scheme}://{request.get_host()}":
        return HttpResponseForbidden()
    path="/"+resource
    if resource.startswith("scoring-replay/"):
        events=request.GET.getlist("event")
        prefix=f"host-{settings.REPLAY_NAMESPACE}-"
        key=events[0].removeprefix(prefix) if len(events)==1 and events[0].startswith(prefix) else ""
        if not key.isascii() or not key.isdigit() or len(key)>18 or not scoped_rounds(user,Round.objects.filter(event_id=int(key))).exists():
            return HttpResponseForbidden()
        path+="?"+urlencode({"event":events[0]})
    body=request.body if whep else None
    if body and len(body)>65536: return HttpResponse(status=413)
    # The replay service uses a non-loopback Host header to select its read-only view.
    headers={"Host":"field-viewer.local"}
    for k in ("Range","If-Match","Content-Type"):
        if k in request.headers: headers[k]=request.headers[k]
    upstream=http.client.HTTPConnection("127.0.0.1",8475,timeout=12)
    try:
        upstream.request(request.method,path,body,headers)
        source=upstream.getresponse()
    except (OSError,http.client.HTTPException):
        upstream.close()
        return HttpResponse("回放服务尚未就绪",status=503)
    async def stream():
        last_check=monotonic()
        try:
            while True:
                if monotonic()-last_check>5:
                    if not await sync_to_async(bound)(user): break
                    last_check=monotonic()
                data=await asyncio.to_thread(source.read1,65536)
                if not data: break
                yield data
        finally:
            source.close()
            upstream.close()
    response=StreamingHttpResponse(stream(),status=source.status,content_type=source.getheader("Content-Type","application/octet-stream"))
    for k in ("Content-Length","Content-Range","Accept-Ranges","ETag","Link","Accept-Patch","Location","Cache-Control"):
        if source.getheader(k): response[k]=source.getheader(k)
    return response
