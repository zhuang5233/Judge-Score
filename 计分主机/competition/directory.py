"""Meeting-owned athletes and age groups. Registration remains the competition record."""
from collections import defaultdict
from io import BytesIO
from uuid import uuid4
from zipfile import BadZipFile
from xml.etree.ElementTree import ParseError

from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.admin.models import CHANGE, LogEntry
from django.db import transaction
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.worksheet.datavalidation import DataValidation

from . import meeting_athletes as old, registration as reg
from .models import Meeting, Round, Registration, TeamRoster, TeamDeclarationAccess

HEADERS = ("号码布","姓名","性别","出生年份","单位","组别")
FIELDS = ("bib","name","sex","birth_year","unit","age")
TABS = [("info","赛事资料"),("course","场地信息"),("groups","组别管理"),("pool","运动员库"),("staff","竞赛人员库"),("items","小项设置")]


def age_of(group):
    for prefix in ("男子","女子","混合团体","混合"):
        if group.startswith(prefix):
            return group[len(prefix):].strip()
    return group


def groups(m):
    if m.age_groups is not None:
        return m.age_groups
    return list(dict.fromkeys(age for group in Round.objects.filter(event__meeting=m,event__archived=False)
                              .order_by("pk").values_list("group",flat=True) if (age:=age_of(group))))


def directory(m, save_links=False):
    if m.athletes is not None:
        return m.athletes
    # Keep old competition codes, draw order, declarations and published results intact.
    pool = {}
    links = {}
    for p in old.people(old.scopes(m)):
        key = p["key"][:32]
        items = p["items"]
        individual = next((i for i in items if i["row"]),None)
        pool[key] = dict(name=p["name"],unit=p["unit"],sex=p["sex"],birth_year=p["birth_year"],
                         bib=individual["bib"] if individual else "",age=age_of((individual or items[0])["stage"].group))
        for item in items:
            if item["row"]:
                if save_links:
                    Registration.objects.filter(pk=item["row"].pk).update(pool_key=key)
                item["row"].pool_key=key
            else:
                r=item["stage"]
                links[r.event_id,r.discipline,r.group,item["code"]]=key
    if save_links:
        for roster in TeamRoster.objects.filter(event__meeting=m,event__archived=False):
            for member in roster.members:
                identity=(roster.event_id,roster.discipline,roster.group,member["athlete"])
                if identity in links:
                    member["pool_key"]=links[identity]
            roster.save(update_fields=["members"])
    return pool


def profile(data,m):
    p=old.checked(old.Profile(data))
    age=data.get("age","").strip()
    if age and age not in m.age_groups:
        raise ValueError("请从本届组别中选择")
    bib=data.get("bib","").strip()
    if len(bib)>20:
        raise ValueError("号码布最多 20 字符")
    if p["birth_year"] and m.details.get("date") and p["birth_year"]>int(m.details["date"][:4]):
        raise ValueError("出生年份超过比赛年份")
    return dict(p,age=age,bib=bib)


def bib_key(value):
    return value.lstrip("0") or "0" if value.isdecimal() else value


def put(m,p,key=None):
    if key and key not in m.athletes:
        raise ValueError("运动员已移除")
    for uid,other in m.athletes.items():
        if uid==key:
            continue
        if p["bib"] and p["sex"]==other["sex"] and bib_key(p["bib"])==bib_key(other["bib"]):
            raise ValueError(f'{p["sex"]}子号码布 {p["bib"]} 已使用')
        if all(other[k]==p[k] for k in ("name","unit","sex","birth_year")) and not (p["bib"] and other["bib"]):
            raise ValueError("同名同单位请填写不同号码布")
    m.athletes[key or uuid4().hex]=p


def template(m):
    book=Workbook()
    sheet=book.active
    sheet.title="运动员"
    sheet.append(HEADERS)
    sheet.freeze_panes="B2"
    sheet.row_dimensions[1].height=28
    for cell,width in zip(sheet[1],(14,18,12,16,40,24)):
        cell.fill=PatternFill("solid",fgColor="002395")
        cell.font=Font(color="FFFFFF",bold=True)
        sheet.column_dimensions[cell.column_letter].width=width
    sheet.column_dimensions["A"].number_format="@"
    ref=book.create_sheet("赛事")
    ref.append([str(m.pk)])
    ages=groups(m)
    for age in ages:
        ref.append([age])
        ref.cell(ref.max_row,1).data_type="s"
    ref.sheet_state="hidden"
    choices={"C":'"男,女"'}
    if ages:
        choices["F"]=f"'{ref.title}'!$A$2:$A${len(ages)+1}"
    for col,formula in choices.items():
        rule=DataValidation(type="list",formula1=formula,allow_blank=True,showErrorMessage=True)
        sheet.add_data_validation(rule)
        rule.add(f"{col}2:{col}5001")
    out=BytesIO()
    book.save(out)
    res=HttpResponse(out.getvalue(),content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    res["Content-Disposition"]="attachment; filename*=UTF-8''"+reg.quote(m.title+"-运动员库.xlsx")
    return res


def upload(m,file):
    if not file or file.size>2*1024*1024:
        raise ValueError("请选择 2 MB 以内的赛事模板")
    book=load_workbook(file,read_only=True)
    try:
        if "赛事" not in book or book["赛事"]["A1"].value!=str(m.pk) or "运动员" not in book:
            raise ValueError("请使用本届运动员库模板")
        sheet=book["运动员"]
        if sheet.max_row>5001 or sheet.max_column!=6 or next(sheet.values,())!=HEADERS:
            raise ValueError("请保留六列表头，名单上限 5000 行")
        seen=set()
        for line,row in enumerate(sheet.iter_rows(min_row=2,values_only=True),2):
            if not any(x is not None for x in row):
                continue
            try:
                data={k:str(v).strip() for k,v in zip(FIELDS,row) if v is not None}
                p=profile(data,m)
                marker=tuple(p.values())
                if marker in seen:
                    raise ValueError("名单重复")
                seen.add(marker)
                if p not in m.athletes.values():
                    put(m,p)
            except ValueError as exc:
                raise ValueError(f"第 {line} 行 · {exc}") from exc
        if not seen:
            raise ValueError("名单为空")
    finally:
        book.close()


def change_group(m,data):
    names=m.age_groups
    op=data["op"]
    old_name=data.get("old","")
    if op=="sort":
        order=data.getlist("order")
        if sorted(order)!=sorted(names):
            raise ValueError("请刷新组别列表")
        m.age_groups=order
        return
    if old_name and old_name not in names:
        raise ValueError("该组别已变化")
    name=data.get("name","").strip()
    if op=="drop":
        if not old_name or name==old_name or (name and name not in names):
            raise ValueError("请选择有效的转入组别")
    elif not name or len(name)>80 or name in names or name=="不设组别":
        raise ValueError("组别名须唯一，长度为 1 至 80 字")
    if not old_name:
        names.append(name)
        return
    for p in m.athletes.values():
        if p["age"]==old_name:
            p["age"]=name
    for r in old.scopes(m).values():
        if age_of(r.group)!=old_name:
            continue
        new=r.group[:-len(old_name)]+name
        scope=dict(event=r.event,discipline=r.discipline)
        if not new or Round.objects.filter(**scope,group=new).exists():
            raise ValueError(f"{r.event.title} 已有该组，请先分开处理参赛名单")
        for model in (Round,Registration,TeamRoster,TeamDeclarationAccess):
            model.objects.filter(**scope,group=r.group).update(group=new)
    if op=="drop":
        names.remove(old_name)
    else:
        names[names.index(old_name)]=name


def sync_profiles(m,keys,user):
    for r in old.scopes(m).values():
        if r.discipline=="AE":
            for row in reg.entries(r).filter(pool_key__in=keys):
                p=m.athletes[row.pool_key]
                old.check_group(r,p)
                form=reg.AthleteForm(dict(p,seed=row.seed,fis=row.fis),r=r,instance=row)
                old.checked(form)
                reg.save_person(form,user)
        else:
            roster=reg.roster_for_edit(r)
            members=[v.copy() for v in roster.members]
            for member in members:
                uid=member.get("pool_key",member["athlete"])
                if uid in keys:
                    p=m.athletes[uid]
                    member.update(name=p["name"],gender=p["sex"],unit=p["unit"],birth_year=p["birth_year"])
                    old.check_group(r,p)
            if members!=roster.members:
                old.validate_team(r,members)
                reg.save_members(r,roster,members,user)


def assignments(m,options):
    links=defaultdict(list)
    for row in Registration.objects.filter(event__meeting=m,event__archived=False,discipline="AE",removed=False):
        r=options.get((row.event_id,row.discipline,row.group))
        if r:
            links[row.pool_key or row.code].append(r)
    for roster in TeamRoster.objects.filter(event__meeting=m,event__archived=False):
        r=options.get((roster.event_id,roster.discipline,roster.group))
        if r:
            for member in roster.members:
                links[member.get("pool_key",member["athlete"])].append(r)
    if m.athletes is None:
        for p in old.people(options):
            links[p["key"][:32]]=[i["stage"] for i in p["items"]]
    return links


def individuals(m,r,keys,user,remove):
    if r.discipline!="AE":
        raise ValueError("请选择个人赛")
    current={row.pool_key:row for row in reg.entries(r)}
    for uid in keys:
        if remove:
            if uid not in current:
                raise ValueError("该运动员不在本项")
            reg.remove_registration(current[uid],user)
        elif uid not in current:
            old.check_group(r,m.athletes[uid])
            row=Registration(event=r.event,discipline="AE",group=r.group,code=uid,pool_key=uid)
            form=reg.AthleteForm(m.athletes[uid],r=r,instance=row)
            old.checked(form)
            reg.save_person(form,user)


def change(m,request):
    from .assignments import team_action
    data=request.POST
    op=data["op"]
    user=request.user
    keys=set(data.getlist("keys"))
    if keys-m.athletes.keys() or (not keys and op in ("join","leave","delete")):
        raise ValueError("请选择本届运动员")
    if op in ("group","sort","drop"):
        change_group(m,data)
    elif op=="upload":
        upload(m,request.FILES.get("file"))
    elif op=="person":
        key=data.get("key")
        put(m,profile(data,m),key)
        if key:
            sync_profiles(m,{key},user)
    elif op=="number":
        first=int(data["first"])
        if first<1 or first>999999:
            raise ValueError("请核对起始号码")
        used={(p["sex"],bib_key(p["bib"])) for p in m.athletes.values() if p["bib"]}
        next_number={}
        changed=set()
        for uid,p in sorted(m.athletes.items(),key=lambda kv:(kv[1]["unit"],kv[1]["name"])):
            if p["bib"] or (keys and uid not in keys):
                continue
            sex=p["sex"]
            number=next_number.get(sex,first)
            while (sex,str(number)) in used:
                number+=1
            p["bib"]=str(number)
            next_number[sex]=number+1
            changed.add(uid)
        sync_profiles(m,changed,user)
    elif op=="delete":
        if keys.intersection(assignments(m,old.scopes(m))):
            raise ValueError("请先从参赛小项中移出已报名的运动员")
        for key in keys:
            del m.athletes[key]
    else:
        r=get_object_or_404(Round,pk=data["stage"],event__meeting=m,event__archived=False)
        if op in ("join","leave"):
            individuals(m,r,keys,user,op=="leave")
        elif op in ("team","renumber","remove_team"):
            team_action(m,r,data,user)
        else:
            raise ValueError("操作无效")
        return f"/round/{r.pk}/allocation/"
    return f"/meet/{m.pk}/pool/"+("?tab=groups" if op in ("group","sort","drop") else "")


@staff_member_required
@require_http_methods(["GET","POST"])
def pool(request,pk,download=False,allocation=False,origin=None):
    from .assignments import roles,by_team,SLOTS,panel_role,panel_action
    from .meeting_staff import choices
    from .workspace import NAV,meeting_round
    if not request.user.is_superuser:
        return HttpResponse(status=403)
    r=None
    if allocation:
        r=get_object_or_404(Round,pk=pk,event__archived=False,event__meeting__isnull=False)
        pk=r.event.meeting_id
    if request.method=="POST":
        try:
            with transaction.atomic():
                m=get_object_or_404(Meeting.objects.select_for_update(),pk=pk)
                if request.POST.get("revision")!=str(m.revision):
                    raise ValueError("赛事资料已更新，请刷新后操作")
                list(m.event_set.select_for_update().order_by("pk"))
                fields=["revision"]
                if request.POST["op"]=="panel":
                    stage=get_object_or_404(Round,pk=request.POST["stage"],event__meeting=m,event__archived=False)
                    panel_action(m,stage,request.POST)
                    target=f"/round/{stage.pk}/allocation/?tab=panel"
                else:
                    m.age_groups=groups(m)
                    m.athletes=directory(m,True)
                    fields.extend(["athletes","age_groups"])
                    target=change(m,request)
                m.revision+=1
                m.save(update_fields=fields)
                LogEntry.objects.log_actions(user_id=request.user.pk,queryset=[m],action_flag=CHANGE,
                    change_message=f"赛事资料 {m.revision} · {request.POST['op']} · 轮次 {request.POST.get('stage','—')}")
                return redirect(target)
        except ValueError as exc:
            return HttpResponseBadRequest(str(exc))
        except (KeyError,BadZipFile,InvalidFileException,ParseError):
            return HttpResponseBadRequest("请检查必填项目及 Excel 模板")
    m=get_object_or_404(Meeting,pk=pk)
    if download:
        return template(m)
    tab=request.GET.get("tab","participants" if r else "pool")
    options=old.scopes(m)
    if r and tab=="panel":
        staff=choices(m,r.event).values()
        links=list(r.roundofficial_set.select_related("official"))
        selected={panel_role(link):str(link.official_id) for link in links if panel_role(link)}
        extra={str(link.official_id) for link in links if not panel_role(link)}
        judges=[p for p in staff if p.category=="评分裁判"]
        officials=[p for p in staff if p.category!="评分裁判"]
        return render(request,"competition/directory.html",dict(nav=NAV,m=m,page="entries",tab=tab,
            selection=r,allocation=True,event=r.event,officials=officials,extra=extra,
            stages=[s for s in options.values() if s.event_id==r.event_id],
            sources=[s for s in options.values() if (s.event_id,s.discipline,s.group)!=(r.event_id,r.discipline,r.group) and s.roundofficial_set.exists()],
            roles=[(role,selected.get(role),judges if role.startswith("J") else officials) for role in roles(r)]))
    links=assignments(m,options)
    people=[]
    legacy=None
    if origin and m.athletes is None:
        legacy={p["key"][:32]:p for p in old.context(origin,request.GET)["people"]}
    for uid,p in directory(m).items():
        if legacy is not None and uid not in legacy and any(request.GET.get(k) for k in ("q","item","age")):
            continue
        if legacy is not None and uid in legacy:
            p=dict(p,ages=legacy[uid]["ages"],legacy_key=legacy[uid]["key"])
        items=links[uid]
        people.append(dict(p,uid=uid,key=p.get("legacy_key",uid),items=items,joined=bool(r and any(
            i.event_id==r.event_id and i.discipline==r.discipline and i.group==r.group for i in items))))
    people.sort(key=lambda p:(p["unit"],p["name"]))
    context=dict(nav=NAV,m=m,page="entries",tab=tab,meeting_tabs=TABS,ages=groups(m),people=people,
                 units=sorted({p["unit"] for p in people}),options=options.values(),selection=r or origin or meeting_round(m),allocation=allocation)
    if r:
        roster=reg.roster_for_edit(r)
        teams=[]
        for number,members in by_team(roster.members).items():
            slots={v["gender"]+"替补" if r.discipline=="AET" and v["slot"]=="替补" else v["slot"]:
                   v.get("pool_key",v["athlete"]) for v in members}
            if m.athletes is None:
                for p in old.people(options):
                    for i in p["items"]:
                        if i["member"] in members:
                            for slot,code in slots.items():
                                if code==i["code"]:
                                    slots[slot]=p["key"][:32]
            teams.append(dict(number=number,members=members,owner=members[0]["owner"],slots=slots,team_name=members[0].get("team_name",""),
                              pending=number.startswith("待编-")))
        if r.discipline=="AET":
            teams.sort(key=lambda team:(team["owner"],team["team_name"]))
        context.update(teams=teams,version=roster.version,slots=SLOTS.get(r.discipline,()),
                       event=r.event,age=age_of(r.group),sex=reg.group_sex(r),
                       stages=[s for s in options.values() if s.event_id==r.event_id])
    return render(request,"competition/directory.html",context)
