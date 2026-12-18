from collections import defaultdict
from hashlib import sha256
from django.contrib.admin.views.decorators import staff_member_required
from django.db import transaction
from django.db.models import F,Max
from django.http import HttpResponse
from django.shortcuts import get_object_or_404,redirect,render
from .declarations import for_jump
from .models import Attempt,Event,Record,Round
from .registration import entries
from .teams import roster_for


def candidates(r):
    rows=list(entries(r).exclude(bib="").order_by("pk"))
    if r.discipline!="AET":return {a.bib:[(a,None)] for a in rows}
    roster=roster_for(r)
    by_code={a.code:a for a in rows}
    by_bib={a.bib:a for a in rows}
    teams=defaultdict(list)
    for m in roster.members if roster else []:
        row=by_code.get(m["athlete"]) or by_bib.get(m["bib"])
        if row and m["slot"]!="替补":
            teams[m["team"]].append((row,int(m["slot"])))
    return {team:sorted(v,key=lambda item:item[1]) for team,v in teams.items() if len(v)==3}


@staff_member_required
@transaction.atomic
def lineup(request,pk):
    if not request.user.is_superuser:return HttpResponse(status=403)
    r=get_object_or_404(Round.objects.select_for_update(),pk=pk)
    event=Event.objects.select_for_update().get(pk=r.event_id)
    if request.method=="POST" and event.archived:
        return HttpResponse("请先在赛事库取消归档",status=409)
    starts=list(Attempt.objects.select_for_update().filter(round=r).order_by("jump","sequence"))
    units=candidates(r)
    by_unit=defaultdict(list)
    for a in starts: by_unit[a.team if r.discipline=="AET" else a.bib].append(a)
    revision=sha256(str([(a.pk,a.revision,a.sequence,a.status) for a in starts]+
                         [(k,[(row.pk,row.revision,slot) for row,slot in v]) for k,v in units.items()]).encode()).hexdigest()
    if request.method!="POST":
        return render(request,"competition/lineup.html",dict(r=r,units=units,order=" ".join(by_unit),revision=revision))
    if request.POST.get("revision")!=revision:return HttpResponse("名单或比赛状态已更新，请刷新",status=409)
    ordered=request.POST.get("order","").split()
    if len(ordered)!=len(set(ordered)) or not set(ordered)<=units.keys()|by_unit.keys():
        return HttpResponse("名单包含重复或未登记的号码／队号",status=400)
    if not ordered:return HttpResponse("须保留至少一个参赛单位",status=400)
    removed=by_unit.keys()-set(ordered)
    for key in removed:
        if any(a.status!="就绪" or a.start_snapshot or a.scorecard_set.exists() for a in by_unit[key]):
            return HttpResponse(f"{key} 号已有出场记录，请保留该号码，在控制台处理比赛状态。",status=409)
    old=max((a.sequence for a in starts),default=0)
    offset=max(old,len(ordered)*3)+1
    if offset>100000000:return HttpResponse("顺序号超出范围",status=400)
    Attempt.objects.filter(round=r).update(sequence=F("sequence")+offset)
    for key in removed:
        for a in by_unit[key]:
            Record.objects.create(attempt=a,operator=request.user,note=f"管理员撤出本轮 · 原状态 {a.status} · 原序 {a.sequence}")
            a.status="取消编排"
            a.revision+=1
            a.save(update_fields=["status","revision"])
    pos=defaultdict(int)
    for key in ordered:
        if key in by_unit:
            for a in sorted(by_unit[key],key=lambda v:(v.jump,v.member or 0)):
                pos[a.jump]+=1
                new_pos=pos[a.jump]
                if a.sequence!=new_pos:
                    Record.objects.create(attempt=a,operator=request.user,note=f"管理员调整本轮顺序 {a.sequence} → {new_pos}")
                a.sequence=new_pos
                a.revision+=1
                a.save(update_fields=["sequence","revision"])
        else:
            for jump in range(1,r.jumps+1):
                for row,slot in units[key]:
                    pos[jump]+=1
                    a=Attempt.objects.create(round=r,registration=row,sequence=pos[jump],jump=jump,name=row.name,
                        bib=row.bib,unit=row.unit,team=key if slot else "",member=slot,**for_jump(row,r,jump))
                    Record.objects.create(attempt=a,operator=request.user,note=f"管理员增补本轮 · 顺序 {a.sequence}")
    return redirect(f"/?page=starts&tab=order&round={pk}")
