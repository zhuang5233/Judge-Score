from django.contrib.admin.views.decorators import staff_member_required
from django.db import transaction
from django.db.models import Max
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.core.exceptions import ValidationError
from .difficulty import edited_dd
from .models import Attempt, Declaration, Event, Record, Registration, Round
from .registration import entries
from .teams import roster_for

FIELDS=("code","ramp","right_ramp","dd","dd_category","dd_manual")

def declaration_values(obj):
    if not obj or not obj.pk:return {}
    return {k:str(getattr(obj,k)) if k=="dd" else getattr(obj,k) for k in FIELDS}


def store_attempt(a,operator=None):
    decl,created=Declaration.objects.get_or_create(round=a.round,jump=a.jump,registration_id=a.registration_id,
        defaults={k:getattr(a,k) for k in FIELDS})
    before={} if created else declaration_values(decl)
    for key in FIELDS: setattr(decl,key,getattr(a,key))
    decl.revision+=1
    decl.save()
    if operator:
        from .models import DeclarationChange
        DeclarationChange.objects.create(declaration=decl,before=before,after=declaration_values(decl),operator=operator)

def for_jump(row,r,jump):
    decl=Declaration.objects.filter(registration=row,round=r,jump=jump).first() if row else None
    if decl: return {k:getattr(decl,k) for k in FIELDS}
    return dict(code="",ramp="",dd=None,dd_category={"男":"M","女":"F"}.get(row.sex,"") if row else "",dd_manual=False)

def sync_entry(row,operator):
    linked=Attempt.objects.filter(registration=row)
    for a in linked:
        if (a.bib,a.name,a.unit)!=(row.bib,row.name,row.unit) and row.bib:
            old=f"{a.bib} {a.name} {a.unit}"
            a.bib,a.name,a.unit=row.bib,row.name,row.unit
            a.revision+=1
            a.save(update_fields=["bib","name","unit","revision"])
            Record.objects.create(attempt=a,operator=operator,note=f"报名更正 {old} → {a.bib} {a.name} {a.unit}")
    if row.status!="已确认" or not row.bib:
        if row.status=="退赛":
            for a in linked.filter(status="就绪"):
                a.status="退赛"; a.revision+=1
                a.save(update_fields=["status","revision"])
                Record.objects.create(attempt=a,operator=operator,note="报名撤回 · 本场未出发跳次标记退赛")
        return
    rounds=list(Round.objects.filter(event=row.event,discipline=row.discipline,group=row.group))
    targets={name for r in rounds for name in (r.next_phase,r.repechage) if name}
    for r in rounds:
        if r.name in targets: continue
        team=""; member=None
        if r.discipline=="AET":
            roster=roster_for(r)
            m=next((m for m in roster.members if m["athlete"]==row.code and m["slot"]!="替补"),None) if roster else None
            if not m: continue
            team,member=m["team"],int(m["slot"])
        seq=Attempt.objects.filter(round=r).aggregate(n=Max("sequence"))["n"] or 0
        for jump in range(1,r.jumps+1):
            a=Attempt.objects.filter(round=r,jump=jump,bib=row.bib).exclude(status="取消编排").first()
            if a:
                if a.registration_id==row.pk and a.status=="退赛" and a.record_set.filter(note__startswith="报名撤回").exists():
                    a.status="就绪"; a.revision+=1
                    a.save(update_fields=["status","revision"])
                    Record.objects.create(attempt=a,operator=operator,note="报名恢复 · 首轮返回待发")
                if a.registration_id is None and a.name==row.name:
                    a.registration=row
                    a.save(update_fields=["registration"])
                continue
            Attempt.objects.create(round=r,registration=row,jump=jump,sequence=seq+1,bib=row.bib,name=row.name,unit=row.unit,
                                  team=team,member=member,**for_jump(row,r,jump))

class Conflict(ValueError):
    pass


def save_declaration(row,r,jump,data,operator):
    a=Attempt.objects.select_for_update().filter(registration=row,round=r,jump=jump).first()
    if a and (a.start_snapshot or a.started_at or a.status not in ("就绪","收分中")):
        raise Conflict("本跳已出发或结束，请在控制台使用更正申报。")
    decl=Declaration.objects.select_for_update().filter(round=r,jump=jump,registration=row).first()
    if "revision" in data and data.get("revision")!=str(decl.revision if decl else 0):
        raise Conflict("该跳申报已经变更，请刷新")
    code=data.get("code","").strip()
    ramp=data.get("ramp","").strip()
    category=data.get("dd_category","")
    if category not in ("","M","F") or not code or not ramp: raise ValueError("请核对动作、台号和 DD 栏别")
    if r.unique_codes and Declaration.objects.filter(round=r,registration=row,code=code).exclude(jump=jump).exists():
        raise ValueError("本轮规程禁止重复申报同一动作")
    before=declaration_values(decl)
    obj=decl or Declaration(registration=row,round=r,jump=jump,**({k:getattr(a,k) for k in FIELDS} if a else {}))
    try:
        factor=edited_dd(obj,code,category,data)
        mode=data.get("dd_mode","keep")
        obj.dd_manual=mode=="manual" or (mode=="keep" and obj.dd_manual and obj.code==code and obj.dd_category==category)
        obj.right_ramp=data.get("right_ramp",obj.right_ramp).strip() if r.discipline=="AES" else ""
        obj.code,obj.ramp,obj.dd,obj.dd_category=code,ramp,factor,category
        if decl: obj.revision+=1
        obj.full_clean()
        if a:
            for key in FIELDS: setattr(a,key,getattr(obj,key))
            a.full_clean()
    except ValidationError as exc: raise ValueError(str(exc)) from exc
    obj.save()
    from .models import DeclarationChange
    DeclarationChange.objects.create(declaration=obj,before=before,after=declaration_values(obj),operator=operator)
    if a:
        a.revision+=1
        a.save()
        Record.objects.create(attempt=a,operator=operator,note=f"变更申报 · {code}/{factor}/{ramp}")


def import_sheet(request,r):
    import csv
    from io import BytesIO,StringIO
    from zipfile import BadZipFile
    upload=request.FILES.get("sheet")
    if not upload or upload.size>2*1024*1024:raise ValueError("请上传不超过 2 MiB 的申报表")
    if upload.name.lower().endswith(".xlsx"):
        from openpyxl import load_workbook
        try:
            book=load_workbook(BytesIO(upload.read()),read_only=True,data_only=True)
            try: data=list(book.active.values)
            finally:book.close()
        except (BadZipFile,OSError) as exc:raise ValueError("表格文件无效") from exc
    else:data=list(csv.reader(StringIO(upload.read().decode("utf-8-sig"))))
    if not 1<len(data)<=5001:raise ValueError("文件应有表头及 1 至 5000 条申报")
    header=list(data[0])
    by_bib=header[0:1]==["号码布"]
    columns=["号码布" if by_bib else "编号","轮次","跳次","动作","台号","栏别","DD"]
    has_right=list(data[0])==columns+["右侧台号"]
    if not has_right and list(data[0])!=columns:raise ValueError("请按页面列名和顺序填写表头")
    roster={(row.bib if by_bib else row.code):row for row in entries(r) if not by_bib or row.bib}
    targets={stage.name:stage for stage in Round.objects.filter(event=r.event,discipline=r.discipline,group=r.group)}
    used=set()
    for n,values in enumerate(data[1:],2):
        if not any(x not in (None,"") for x in values):continue
        try:
            code,stage,jump,trick,ramp,sex,dd=[str(x).strip() if x is not None else "" for x in (values[:-1] if has_right else values)]
            row=roster.get(code)
            target=targets.get(stage)
            jump=int(jump)
            if not row or not target or not 1<=jump<=target.jumps:raise ValueError("号码布、轮次或跳次未匹配")
            key=(row.pk,target.pk,jump)
            if key in used:raise ValueError("本表重复申报同一跳")
            used.add(key)
            data_row=dict(code=trick,ramp=ramp,dd_category={"男":"M","女":"F"}.get(sex or row.sex,sex),dd=dd,dd_mode="manual" if dd else "keep",dd_for=trick)
            if has_right:data_row["right_ramp"]=str(values[-1] or "").strip()
            save_declaration(row,target,jump,data_row,request.user)
        except (ValueError,ValidationError) as exc:raise ValueError(f"第 {n} 行：{exc}") from exc


@staff_member_required
@transaction.atomic
def declarations(request,pk):
    if not request.user.is_superuser: return HttpResponse(status=403)
    r=get_object_or_404(Round,pk=pk)
    r.event=Event.objects.select_for_update().get(pk=r.event_id)
    group=entries(r).order_by("code")
    if request.method=="POST":
        if "sheet" in request.FILES:
            try:
                with transaction.atomic(): import_sheet(request,r)
            except (ValueError,UnicodeError) as exc:return HttpResponse(str(exc),status=400)
            return redirect(request.path)
        row=get_object_or_404(group,pk=request.POST.get("entry"))
        try: jump=int(request.POST.get("jump","0"))
        except ValueError:return HttpResponse("跳次无效",status=400)
        if not 1<=jump<=r.jumps: return HttpResponse("跳次无效",status=400)
        if "table_revision" in request.POST and request.POST["table_revision"]!=str(r.event.dd_revision):
            return HttpResponse("动作库已更新，请刷新后保存",status=409)
        try:save_declaration(row,r,jump,request.POST,request.user)
        except Conflict as exc:return HttpResponse(str(exc),status=409)
        except ValueError as exc:return HttpResponse(str(exc),status=400)
        from urllib.parse import urlencode
        params=dict(page="starts",tab="declarations",round=pk,jump=jump)
        if request.POST.get("team"): params["team"]=request.POST["team"]
        return redirect("/?"+urlencode(params))
    from urllib.parse import urlencode
    params=dict(page="starts",tab="declarations",round=pk,jump=request.GET.get("jump","1"))
    if request.GET.get("team"): params["team"]=request.GET["team"]
    return redirect("/?"+urlencode(params))

@staff_member_required
@transaction.atomic
def assign(request,pk):
    if not request.user.is_superuser or request.method!="POST":return HttpResponse(status=403)
    r=get_object_or_404(Round,pk=pk)
    Event.objects.select_for_update().get(pk=r.event_id)
    from .registration import roster_for_edit, save_members, roster_page
    try:
        n=int(request.POST.get("first",1))
        if not 1<=n<=999999: raise ValueError
    except ValueError: return HttpResponse("起始号码须为 1 至 999999",status=400)
    roster=entries(r)
    used=set(roster.values_list("bib",flat=True))
    used.update(Attempt.objects.filter(round__event=r.event,round__group=r.group,round__discipline=r.discipline).values_list("bib",flat=True))
    used.update(str(int(v)) for v in tuple(used) if v and v.isascii() and v.isdigit())
    def next_bib():
        nonlocal n
        while str(n) in used: n+=1
        value=str(n)
        used.add(value)
        n+=1
        return value
    if r.discipline!="AE":
        team_roster=roster_for_edit(r)
        if any(m["team"].startswith("待编-") for m in team_roster.members):
            from .assignments import team_action
            try:
                with transaction.atomic():
                    team_action(r.event.meeting,r,dict(op="number_pending",first=n),request.user)
            except ValueError as exc:
                return HttpResponse(str(exc),status=400)
            return roster_page(r)
        for m in team_roster.members:
            bib=m["bib"]
            used.add(str(int(bib)) if bib and bib.isascii() and bib.isdigit() else bib)
        if any(not m["bib"] for m in team_roster.members):
            members=[dict(m,bib=m["bib"] or next_bib()) for m in team_roster.members]
            try:
                with transaction.atomic(): save_members(r,team_roster,members,request.user)
            except ValueError as exc:return HttpResponse(str(exc),status=400)
    for row in roster.filter(bib="").exclude(status="退赛").order_by("seed","pk"):
        row.bib=next_bib()
        row.status="已确认"
        row.revision+=1
        row.save()
        sync_entry(row,request.user)
    return roster_page(r)
