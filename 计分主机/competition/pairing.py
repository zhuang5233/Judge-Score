import hashlib
import secrets
from django.db.models import Q

from django.contrib.auth import get_user_model, login
from django.contrib.auth.models import Group
from django.contrib.admin.views.decorators import staff_member_required
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.http import HttpResponse, HttpResponseForbidden, HttpResponseBadRequest
from django.shortcuts import render, get_object_or_404, redirect
from .terminal_keys import allocate, code_for, direct_token, short_digest
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from .models import Event, Device, Meeting, Official, Round
from .printing import SECRETARY
from .team_declarations import portal_origin


def positions(count):
    return [*(f"J{i}" for i in range(1,count+1)), "裁判长", "播报员", SECRETARY]


def terminal_rows(devices, origin):
    devices = list(devices)
    if origin:
        changed = [d.pk for d in devices if d.account.is_active and d.entry_origin != origin]
        if changed:
            Device.objects.filter(pk__in=changed, account__is_active=True).update(entry_origin=origin)
    for device in devices:
        if device.account.is_active and device.entry_seed:
            device.entry_code = code_for(device.entry_seed)
            base = origin or device.entry_origin
            if base:
                device.entry_url = f"{base}/{device.entry_code}"
        yield device


def retire(devices):
    get_user_model().objects.filter(pk__in=devices.values("account_id")).update(is_active=False)
    devices.update(ticket="", short_digest=None, entry_seed="", code_digest=None, paired=False, entry_origin="")


@staff_member_required
@require_POST
@transaction.atomic
def issue(request,pk):
    if not request.user.is_superuser: return HttpResponseForbidden()
    event=get_object_or_404(Event,pk=pk,archived=False)
    if event.meeting_id: Meeting.objects.select_for_update().get(pk=event.meeting_id)
    event=get_object_or_404(Event.objects.select_for_update(),pk=pk,archived=False)
    current=event.round_set.filter(pk=request.POST["round"]).first() if request.POST.get("round","").isdecimal() else event.round_set.order_by("pk").first()
    if not current: return HttpResponseBadRequest("请选择本场比赛轮次")
    pos=request.POST.get("position")
    devices=Device.objects.select_for_update().filter(event=event,position=pos)
    device=devices.first()
    if request.POST.get("op")=="revoke":
        if not device: return HttpResponseBadRequest("该岗位尚未配对")
        retire(devices)
        return redirect(f"/?page=devices&round={current.pk}")
    if pos not in positions(current.seats): return HttpResponseBadRequest("岗位不在本轮席位范围内")
    official=None
    if request.POST.get("official"):
        if not request.POST["official"].isdecimal(): return HttpResponseBadRequest("执裁人员无效")
        official=get_object_or_404(Official,event=event,pk=request.POST["official"])
    from .assignments import seat_person
    managed_seat=event.meeting_id and pos.startswith("J")
    assigned=seat_person(current,pos)
    if assigned or managed_seat:
        if official and official!=assigned:
            return HttpResponseBadRequest("请先在小项执裁人员中更换该岗位")
        official=assigned
    name=official.name if official else ("未选派" if managed_seat else request.POST.get("name","").strip())
    if len(name)>80: return HttpResponseBadRequest("姓名最多 80 字")
    if request.POST.get("association") and not name: return HttpResponseBadRequest("请从名单选择人员，或填写姓名")
    back = f"/?page=devices&round={current.pk}"
    if managed_seat:
        existing=Device.objects.filter(event__meeting_id=event.meeting_id,position=pos,account__is_active=True).exclude(entry_seed="").first()
        if existing:
            return redirect(f"{back}#terminal-{existing.pk}")
    if (device and device.account.is_active and device.entry_seed
            and device.official_id == (official.pk if official else None) and device.account.first_name == name):
        return redirect(f"{back}#terminal-{device.pk}")
    # A replacement gets a new identity. Existing scorecards retain their signer.
    scope=Device.objects.filter(event__meeting_id=event.meeting_id,position=pos) if event.meeting_id else devices
    retire(scope)
    account=get_user_model()(username="terminal-"+secrets.token_hex(12),is_staff=True,first_name=name)
    account.set_unusable_password()
    account.save()
    group = Group.objects.get_or_create(name=pos)[0] if pos==SECRETARY else Group.objects.get(name=pos)
    account.groups.set([group])
    device=device or Device(event=event,position=pos)
    device.account=account
    device.official=official
    device.paired=False
    device.short_digest=None
    device.ticket=""
    device.entry_origin=portal_origin("/terminal-health/",b"aerial-terminal-portal")
    while True:
        device.entry_seed, device.code_digest = allocate(Device)
        try:
            with transaction.atomic():
                device.save()
            break
        except IntegrityError:
            if not Device.objects.filter(code_digest=device.code_digest).exists():
                raise
    return redirect(f"{back}#terminal-{device.pk}")


def active_devices():
    return Device.objects.select_related("account", "event").filter(account__is_active=True,event__archived=False)


def link_device(devices, token):
    if "." not in token:
        return devices.filter(ticket=hashlib.sha256(token.encode()).hexdigest()).first()
    pk, _, signature = token.partition(".")
    if not pk.isascii() or not pk.isdigit() or len(pk)>18 or len(signature)!=32:
        return None
    device=devices.filter(pk=int(pk)).first()
    if device and device.entry_seed and token.isascii() and secrets.compare_digest(token, direct_token(device.pk, device.entry_seed)):
        return device
    return None


def enter(request, device):
    request.terminal_id=device.pk
    request.terminal_prefix=f"/terminal/{device.pk}"
    if not device.paired:
        device.paired=True
        device.save(update_fields=["paired"])
    login(request,device.account,backend="django.contrib.auth.backends.ModelBackend")
    r=device.event.round_set.order_by("pk").first()
    return redirect(f"/?round={r.pk}" if r else "/")


@never_cache
@require_http_methods(["GET","POST"])
def join(request, code=None):
    direct = code is not None
    if request.method=="GET" and not direct:
        return render(request,"competition/join.html")
    if request.method=="POST" and request.user.is_superuser:
        return HttpResponseBadRequest("当前是管理员窗口，请在岗位电脑或独立浏览器窗口进入")
    bucket="terminal-pair:"+hashlib.sha256(request.META.get("REMOTE_ADDR","").encode()).hexdigest()
    if cache.get(bucket,0)>=12:
        return render(request,"competition/join.html",{"error":"尝试过于频繁，请一分钟后再输入。"},status=429)
    if not direct:
        code=request.POST.get("code","").replace(" ","").replace("-","")
    if len(code)==8 and code.isascii() and code.isdigit():
        digest=short_digest(code)
        with transaction.atomic():
            devices=active_devices()
            if request.method=="POST":
                devices=devices.select_for_update(of=("self",))
            device=devices.filter(Q(code_digest=digest)|Q(short_digest=digest)).first()
            if device:
                if request.method=="GET":
                    if getattr(request,"terminal_id",None)!=device.pk:
                        return redirect(f"/terminal/{device.pk}/{code}")
                    return render(request,"competition/pair.html",{"device":device})
                return enter(request, device)
    if not cache.add(bucket,1,60):
        try:
            cache.incr(bucket)
        except ValueError:
            cache.add(bucket,1,60)
    return render(request,"competition/join.html",{"error":"岗位码无效，请向管理员核对当前岗位码。"},status=400)


@never_cache
@require_http_methods(["GET","POST"])
def redeem(request,token):
    if request.method=="GET":
        device=link_device(active_devices(), token)
        if device:
            if getattr(request,"terminal_id",None)!=device.pk:
                return redirect(f"/terminal/{device.pk}/pair/{token}/")
            return render(request,"competition/pair.html",{"device":device})
    else:
        if request.user.is_superuser: return HttpResponseBadRequest("请在岗位电脑或独立浏览器窗口进入")
        with transaction.atomic():
            device=link_device(active_devices().select_for_update(of=("self",)), token)
            if device: return enter(request, device)
    return HttpResponseBadRequest("岗位地址无效，请向管理员核对当前入口。")


def scoped_rounds(user,qs):
    device=Device.objects.filter(account=user).select_related("event__meeting").first()
    if not device:return qs
    if device.event.meeting_id:
        return qs.filter(event__meeting_id=device.event.meeting_id)
    return qs.filter(event_id=device.event_id)

def replay_access(request):
    from urllib.parse import parse_qs,urlsplit
    from django.conf import settings
    from django.http import HttpResponse
    from .views import role
    if not request.user.is_authenticated or not request.user.is_staff:
        return HttpResponseForbidden()
    if role(request.user) not in ["管理员","裁判长",*(f"J{i}" for i in range(1,8))]:
        return HttpResponseForbidden()
    original=urlsplit(request.headers.get("X-Forwarded-Uri",""))
    if original.path.startswith("/scoring-replay/"):
        event=parse_qs(original.query).get("event",[""])[0]
        prefix="host-"+settings.REPLAY_NAMESPACE+"-"
        key=event.removeprefix(prefix)
        if not event.startswith(prefix) or not key.isascii() or not key.isdigit() or len(key)>18:
            return HttpResponseForbidden()
        if not request.user.is_superuser and (not Device.objects.filter(account=request.user).exists() or not scoped_rounds(request.user,Round.objects.filter(event_id=int(key))).exists()):
            return HttpResponseForbidden()
    return HttpResponse(status=204)
