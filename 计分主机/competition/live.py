import asyncio
import json
from importlib import import_module
from time import monotonic
from types import SimpleNamespace

from asgiref.sync import sync_to_async
from django.conf import settings
from django.contrib.auth import get_user
from django.db.models import Max
from django.http import HttpResponseForbidden, JsonResponse, StreamingHttpResponse

from .models import Device, Record, Round
from .pairing import scoped_rounds
from .venue_updates import subscribe
from .views import public_updates, role, seat_updates


async def events(request,pk):
    user=await request.auser()
    if not user.is_active or not user.is_staff:
        return HttpResponseForbidden()
    job=await sync_to_async(role)(user)
    if not job:
        return HttpResponseForbidden()
    if not await sync_to_async(lambda: scoped_rounds(user,Round.objects.filter(pk=pk)).exists())():
        return HttpResponseForbidden()

    session_store=import_module(settings.SESSION_ENGINE).SessionStore
    session_key=request.session.session_key
    terminal_id=getattr(request,"terminal_id",None)

    def state():
        # Re-read the session and permissions because an open request can outlive a pairing.
        current=get_user(SimpleNamespace(session=session_store(session_key=session_key)))
        if current.pk!=user.pk or not current.is_staff or role(current)!=job:
            return None
        if terminal_id is not None and not Device.objects.filter(
            pk=terminal_id,account=current,paired=True,event__archived=False
        ).exists():
            return None
        rounds=scoped_rounds(current,Round.objects.filter(pk=pk))
        if job!="管理员":
            rounds=rounds.filter(event__archived=False)
        stage=rounds.select_related("event__meeting").first()
        if stage is None:
            return None
        records=public_updates(pk) if job=="播报员" else Record.objects.filter(attempt__round_id=pk)
        if job.startswith("J"):
            records=seat_updates(records,job)
        cursor=records.aggregate(n=Max("pk"))["n"] or 0
        meeting=stage.event.meeting
        target=meeting.live_round if meeting and meeting.live_round else pk
        return {"cursor":cursor,"round":target,"operator":current.pk}

    terminal=request.GET.get("terminal")=="1"
    read=sync_to_async(state)
    current=await read()
    if current is None:
        return HttpResponseForbidden()
    if request.GET.get("once")=="1":
        response=JsonResponse(current if terminal else current["cursor"],safe=terminal)
        response["Cache-Control"]="no-store"
        return response

    async def stream():
        yield "retry: 1000\n\n"
        with subscribe() as signal:
            previous=None
            heartbeat=monotonic()+10
            while True:
                signal.clear()
                current=await read()
                if current is None:
                    yield "event: unpaired\ndata: 1\n\n"
                    return
                if terminal:
                    value=current
                elif job!="管理员" and current["round"]!=pk:
                    yield f'event: switch\ndata: {current["round"]}\n\n'
                    return
                else:
                    value=current["cursor"]
                if value!=previous:
                    yield f'id: {current["cursor"]}\ndata: {json.dumps(value)}\n\n'
                    previous=value
                    heartbeat=monotonic()+10
                elif monotonic()>=heartbeat:
                    yield ": keepalive\n\n"
                    heartbeat=monotonic()+10
                try:
                    await asyncio.wait_for(signal.wait(),timeout=max(0,heartbeat-monotonic()))
                except TimeoutError:
                    pass
    response=StreamingHttpResponse(stream(),content_type="text/event-stream")
    response["Cache-Control"]="no-store"
    response["X-Accel-Buffering"]="no"
    return response
