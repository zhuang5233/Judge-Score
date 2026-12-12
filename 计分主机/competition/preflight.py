from collections import defaultdict
from django.db import transaction
from django.core.exceptions import ValidationError
from .models import Attempt,Device
from .difficulty import difficulty
from .teams import check_round

@transaction.atomic
def checklist(r):
    issues=[]
    rows=list(Attempt.objects.filter(round=r).order_by("jump","sequence"))
    seen=defaultdict(set)
    if not rows: issues.append("本轮出场单为空")
    for a in rows:
        key=a.bib
        if a.jump in seen[key]: issues.append(f"{a.bib} 号第 {a.jump} 跳重复出场")
        seen[key].add(a.jump)
        if not a.code or not a.ramp or not a.dd: issues.append(f"{a.bib} 号缺动作、DD 或台号")
        elif r.dd_table=="fis20230623" and not a.dd_manual and a.status in ("就绪","收分中") and not a.start_snapshot:
            try:
                if difficulty(a.code,a.dd_category,r.event)!=a.dd: issues.append(f"{a.bib} 号 DD 与锁定系数表不符")
            except ValidationError as exc:issues.extend(exc.messages)
    for bib,jumps in seen.items():
        missing=set(range(1,r.jumps+1))-jumps
        if missing: issues.append(f"{bib} 号缺少第 "+"/".join(map(str,sorted(missing)))+" 跳")
    try:check_round(r)
    except ValueError as exc:issues.append(str(exc))
    devices=Device.objects.filter(event__meeting_id=r.event.meeting_id) if r.event.meeting_id else Device.objects.filter(event=r.event)
    bound=set(devices.filter(paired=True,account__is_active=True).values_list("position",flat=True))
    unbound=[label for label in [*(f"J{i}" for i in range(1,r.seats+1)),"裁判长","播报员"] if label not in bound]
    return {"issues":issues,"unbound":unbound,"count":len(rows)}

