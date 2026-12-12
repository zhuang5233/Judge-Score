from django.contrib.admin.views.decorators import staff_member_required
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from .declarations import declaration_values
from .difficulty import TABLE, event_table
from .models import Attempt, Declaration, DeclarationChange, Event, Record, Round
from .rules import number


def pending_value(obj, factors):
    if factors is None: return None
    column = obj.dd_category
    if column in factors: return number(factors[column])
    if factors["M"] == factors["F"]: return number(factors["M"])
    return None


def update_pending(event, original, code, factors, user):
    protected = set()
    attempts = Attempt.objects.select_for_update().filter(round__event=event,code=original)
    for a in attempts:
        if a.started_at or a.start_snapshot or a.status not in ("就绪","收分中") or a.scorecard_set.exists():
            protected.add((a.registration_id,a.round_id,a.jump))
            continue
        if a.dd_manual or a.dd is None: continue
        value=pending_value(a,factors)
        if value is None: a.dd_manual=True
        else: a.code,a.dd=code,value
        a.revision+=1
        a.save(update_fields=["code","dd","dd_manual","revision"])
        Record.objects.create(attempt=a,operator=user,note=f"变更申报 · 动作库更新 {a.code} / {a.dd}")
    for d in Declaration.objects.select_for_update().filter(round__event=event,code=original,dd_manual=False):
        if (d.registration_id,d.round_id,d.jump) in protected: continue
        before=declaration_values(d)
        value=pending_value(d,factors)
        if value is None: d.dd_manual=True
        else: d.code,d.dd=code,value
        d.revision+=1
        d.save()
        DeclarationChange.objects.create(declaration=d,operator=user,before=before,after=declaration_values(d))


@staff_member_required
@require_POST
@transaction.atomic
def manage(request,pk):
    if not request.user.is_superuser: return HttpResponse(status=403)
    r=get_object_or_404(Round,pk=pk)
    event=Event.objects.select_for_update().get(pk=r.event_id)
    if str(event.dd_revision)!=request.POST.get("revision"):
        return HttpResponse("动作库已更新，请刷新后保存",status=409)
    table=event_table(event)
    original=request.POST.get("original","")
    code=request.POST.get("code","").strip()
    delete=request.POST.get("op")=="delete"
    if (delete and not original) or (original and original not in table):
        return HttpResponse("原动作不存在",status=400)
    factors=None
    if not delete:
        if not code or len(code)>32 or any(c.isspace() or not c.isprintable() for c in code):
            return HttpResponse("动作代码需为 1 至 32 个非空白字符",status=400)
        if code!=original and code in table: return HttpResponse("动作代码已存在",status=409)
        try:
            m,f=(number(request.POST.get(k,"")) for k in ("M","F"))
            if any(not 0<x<100 or x.as_tuple().exponent < -4 for x in (m,f)):
                raise ValueError("DD 须大于 0、小于 100，最多四位小数")
            factors={"M":format(m,".4f"),"F":format(f,".4f")}
        except ValueError as exc: return HttpResponse(str(exc),status=400)
    if original and (delete or original!=code):
        if original in TABLE: event.dd_overrides[original]=None
        else: event.dd_overrides.pop(original,None)
    if not delete: event.dd_overrides[code]=factors
    event.dd_revision+=1
    event.save(update_fields=["dd_overrides","dd_revision"])
    if original: update_pending(event,original,code,factors,request.user)
    return redirect(f"/?page=starts&tab=dd&round={pk}")
