import csv
from io import StringIO,BytesIO
from decimal import Decimal
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponseForbidden,HttpResponseBadRequest
from django.shortcuts import render,get_object_or_404,redirect
from django.views.decorators.http import require_POST
from .models import Attempt,Round

COLUMNS=["顺序","号码","姓名","单位","跳次","动作","DD","台号","队号","成员"]
def parse(upload):
    if upload.size>2*1024*1024:raise ValueError("名单文件上限 2 MB")
    raw=upload.read()
    if upload.name.lower().endswith(".xlsx"):
        from openpyxl import load_workbook
        wb=load_workbook(BytesIO(raw),read_only=True,data_only=True)
        try: rows=[list(r) for r in wb.active.values]
        finally: wb.close()
    else: rows=list(csv.reader(StringIO(raw.decode("utf-8-sig"))))
    if not rows or rows[0] not in (COLUMNS,COLUMNS+["DD栏别"]): raise ValueError("请使用页面给出的列顺序")
    return [[str(x).strip() if x is not None else "" for x in row] for row in rows[1:] if any(x not in ("",None) for x in row)]

@staff_member_required
@require_POST
def roster(request,pk):
    if not request.user.is_superuser:return HttpResponseForbidden()
    key=f"roster-{pk}"
    errors=[]
    try:
        confirm=request.POST.get("confirm")=="1"
        rows=request.session.get(key) if confirm else parse(request.FILES["file"])
        if not rows or len(rows)>5000:raise ValueError("名单为空、已失效或超过 5000 行")
        with transaction.atomic():
            r=get_object_or_404(Round.objects.select_for_update(),pk=pk)
            from django.db.models import Q
            if Round.objects.filter(event_id=r.event_id,discipline=r.discipline,group=r.group).filter(Q(next_phase=r.name)|Q(repechage=r.name)).exists():
                raise ValueError("该轮出场单由前轮晋级编排生成，请在首轮导入名单")
            existing=set(Attempt.objects.filter(round=r).values_list("jump","sequence"))
            people=set(Attempt.objects.filter(round=r).values_list("jump","bib"))
            declared=set()
            objects=[]
            for n,row in enumerate(rows,2):
                try:
                    category=row[10] if len(row)==11 else ""
                    seq,bib,name,unit,jump,code,dd,ramp,team,member=row[:10]
                    if len(row)>11: raise ValueError("名单列数错误")
                    if r.unique_codes and (bib,code) in declared: raise ValueError("本轮动作重复")
                    declared.add((bib,code))
                    a=Attempt(round=r,sequence=int(seq),jump=int(jump),bib=bib,name=name,unit=unit,code=code,dd_category=category,dd=Decimal(dd or "0"),ramp=ramp,team=team,member=int(member) if member else None)
                    a.full_clean()
                    if (a.jump,a.sequence) in existing or (a.jump,a.bib) in people:raise ValueError("出场序号或号码重复")
                    existing.add((a.jump,a.sequence))
                    people.add((a.jump,a.bib))
                    objects.append(a)
                except (ValueError,ValidationError,ArithmeticError) as exc:errors.append(f"第 {n} 行：{exc}")
            if not errors and confirm:
                if r.event.meeting_id:
                    from .models import Registration
                    from .declarations import store_attempt
                    for a in objects:
                        if r.event.meeting.athletes is not None and not Registration.objects.filter(
                                event=r.event,group=r.group,discipline=r.discipline,removed=False,bib=a.bib).exists():
                            raise ValueError("请先从运动员库添加本项选手")
                        reg,_=Registration.objects.get_or_create(event=r.event,group=r.group,discipline=r.discipline,removed=False,bib=a.bib,defaults=dict(code="导入-"+a.bib,name=a.name,unit=a.unit,status="已确认"))
                        if (a.name,a.unit)!=(reg.name,reg.unit):raise ValueError("号码与本组报名身份不一致，请核对名册")
                        a.registration=reg
                        a.dd_manual=r.dd_table=="local"
                        store_attempt(a,request.user)
                Attempt.objects.bulk_create(objects)
                del request.session[key]
                return redirect(f"/?page=starts&tab=order&round={pk}")
        if errors: request.session.pop(key,None)
        else: request.session[key]=rows
        return render(request,"competition/import.html",dict(round=r,rows=rows,errors=errors,columns=COLUMNS))
    except (ValueError,KeyError,UnicodeError) as exc:return HttpResponseBadRequest(str(exc))
