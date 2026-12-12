import json
from django.http import HttpResponseForbidden, JsonResponse, StreamingHttpResponse
from django.db.models import Max
from asgiref.sync import sync_to_async
from .models import Record, Bulletin
from .views import role,seat_updates,public_updates

async def events(request,pk):
    user=await request.auser()
    if not user.is_active or not user.is_staff:
        return HttpResponseForbidden()
    job=await sync_to_async(role)(user)
    if not job: return HttpResponseForbidden()
    from .pairing import scoped_rounds
    from .models import Round
    if not await sync_to_async(lambda: scoped_rounds(user,Round.objects.filter(pk=pk)).exists())(): return HttpResponseForbidden()
    def cursor():
        qs=public_updates(pk) if job=="播报员" else Record.objects.filter(attempt__round_id=pk)
        if job.startswith("J"): qs=seat_updates(qs,job)
        return qs.aggregate(n=Max("pk"))["n"] or 0
    if request.GET.get("once") == "1":
        value=await sync_to_async(cursor)()
        if request.GET.get("terminal")=="1":
            target=await Round.objects.filter(pk=pk).values_list("event__meeting__live_round",flat=True).afirst()
            response=JsonResponse({"cursor":value,"round":target if target else pk,"operator":user.pk})
        else:
            response=JsonResponse(value,safe=False)
        response["Cache-Control"] = "no-store"
        return response

    async def stream():
        # Legacy pages reconnect after each update, releasing HTTP/1.1 connection slots.
        yield "retry: 1000\n\n"
        if job!="管理员":
            if not await type(user).objects.filter(pk=user.pk,is_active=True).aexists():
                yield "event: unpaired\ndata: 1\n\n"
                return
            target=await Round.objects.filter(pk=pk).values_list("event__meeting__live_round",flat=True).afirst()
            if target and target!=pk:
                yield f"event: switch\ndata: {target}\n\n"
                return
        value=await sync_to_async(cursor)()
        yield f"id: {value}\ndata: {json.dumps(value)}\n\n"
    response=StreamingHttpResponse(stream(),content_type="text/event-stream")
    response["Cache-Control"]="no-store"
    response["X-Accel-Buffering"]="no"
    return response
