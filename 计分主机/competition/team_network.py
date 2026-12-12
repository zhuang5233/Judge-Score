import os
import socket
import re
import hashlib
from urllib.parse import urlsplit


def terminal_cookie_name(name,pk):
    from django.conf import settings
    scope=hashlib.sha256(f"{settings.REPLAY_NAMESPACE}:{pk}".encode()).hexdigest()[:16]
    return f"{name}_{scope}"


class TerminalScope:
    def __init__(self,get_response): self.get_response=get_response

    def __call__(self,request):
        from django.conf import settings
        path=request.path_info
        match=re.fullmatch(r"/terminal/([0-9]{1,18})/(.*)",path)
        if not match and path.startswith(("/replay-view/","/assets/","/scoring-replay/")):
            referrer=urlsplit(request.headers.get("Referer",""))
            if referrer.netloc==request.get_host():
                match=re.fullmatch(r"/terminal/([0-9]{1,18})/(.*)",referrer.path)
        if match:
            request.terminal_id=int(match[1])
            request.terminal_prefix=f"/terminal/{request.terminal_id}"
            if path.startswith(request.terminal_prefix+"/"):
                request.path_info="/"+match[2]
            cookies=request.COOKIES.copy()
            for name in (settings.SESSION_COOKIE_NAME,settings.CSRF_COOKIE_NAME):
                cookies.pop(name,None)
                scoped=request.COOKIES.get(terminal_cookie_name(name,request.terminal_id))
                if scoped:
                    cookies[name]=scoped
            request.COOKIES=cookies
        response=self.get_response(request)
        if hasattr(request,"terminal_id"):
            for name in (settings.SESSION_COOKIE_NAME,settings.CSRF_COOKIE_NAME):
                if name in response.cookies:
                    source=response.cookies[name]
                    scoped=terminal_cookie_name(name,request.terminal_id)
                    response.cookies[scoped]=source.value
                    for attribute,value in source.items():
                        response.cookies[scoped][attribute]=value
                    if request.path.startswith(request.terminal_prefix+"/"):
                        del response.cookies[name]
            location=response.get("Location","")
            if location.startswith("/") and not location.startswith(("//","/terminal/")):
                response["Location"]=request.terminal_prefix+location
        return response


def lan_address():
    configured=os.getenv("AE_TEAM_ADDRESS")
    if configured: return configured
    from .models import HostNetwork
    selected=HostNetwork.objects.filter(pk=1).first()
    if selected and selected.address:return selected.address
    try:
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
            sock.connect(("192.0.2.1",9))
            return sock.getsockname()[0]
    except OSError:
        try:
            return next((addr[4][0] for addr in socket.getaddrinfo(socket.gethostname(),None,socket.AF_INET)
                         if not addr[4][0].startswith("127.")),"")
        except OSError: return ""


class FieldHostMiddleware:
    def __init__(self,get_response): self.get_response=get_response

    def __call__(self,request):
        from django.http import HttpResponseBadRequest
        host=request.get_host().partition(":")[0]
        if host not in {"127.0.0.1","localhost",lan_address()}:
            return HttpResponseBadRequest("请使用主机生成的场内地址")
        return self.get_response(request)



class TerminalGuard:
    def __init__(self,get_response): self.get_response=get_response

    def __call__(self,request):
        from django.http import HttpResponseForbidden
        from django.shortcuts import redirect
        from .field_terminal import bound
        if request.path_info.startswith(("/attempt/","/round/","/live/")) and not bound(request.user):
            if request.method=="GET": return redirect("/join/")
            return HttpResponseForbidden("岗位绑定已失效，请重新配对")
        return self.get_response(request)
