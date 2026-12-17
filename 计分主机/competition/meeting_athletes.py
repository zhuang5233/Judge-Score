"""One meeting-wide roster over the existing registration and team records."""
import csv
import hashlib
import json
from collections import defaultdict
from io import BytesIO, StringIO
from uuid import uuid4
from zipfile import BadZipFile
from xml.etree.ElementTree import ParseError

from django import forms
from django.contrib.admin.views.decorators import staff_member_required
from django.db import transaction
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_http_methods
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.worksheet.datavalidation import DataValidation

from . import registration as reg, teams
from .online_entries import band
from .models import Event, Meeting, Registration, Round, TeamRoster


class Profile(forms.Form):
    name = forms.CharField(label="姓名", max_length=59)
    unit = forms.CharField(label="单位", max_length=100)
    sex = forms.ChoiceField(label="性别", choices=[("男","男"),("女","女")])
    birth_year = forms.IntegerField(label="出生年份", min_value=1850, required=False)


def checked(form):
    if not form.is_valid():
        raise ValueError("；".join(f"{form.fields[k].label if k in form.fields else ''} {' '.join(v)}"
                                  for k,v in form.errors.items()))
    return form.cleaned_data


def age_label(group):
    value = band(group)
    if value in ("", "不设组别", "无"):
        return "不设组别"
    if value in ("青年","成年"):
        return value+"组"
    return value.upper() if value.upper() in ("U14","U19") else value


def scopes(meeting):
    options = {}
    for r in Round.objects.select_related("event").filter(event__meeting=meeting,event__archived=False).order_by("event_id","pk"):
        key = (r.event_id,r.discipline,r.group)
        if key not in options:
            r.age_label = age_label(r.group)
            r.label = f"{r.event.title} · {r.group}"
            options[key] = r
    return options


def people(options):
    groups = []
    def add(r, code, name, unit, sex, bib, year, version, member=None, row=None):
        # Older independent registrations have unrelated keys. Only join a unique
        # exact bib + personal match. Never infer a person from their name alone.
        identity = (name,unit,sex)
        by_code = (identity,code) if len(code)==32 else None
        by_bib = (identity,"bib",bib) if bib and sex else None
        person = links.get(by_code) or links.get(by_bib)
        if person and (r.pk in person["stages"] or (year and person["birth_year"] and year!=person["birth_year"])):
            person = None
        if not person:
            person = dict(name=name,unit=unit,sex=sex,birth_year=year,items=[],stages=set(),versions=[])
            groups.append(person)
        if year:
            person["birth_year"] = year
        if by_code:
            links[by_code] = person
        if by_bib:
            links[by_bib] = person
        person["stages"].add(r.pk)
        person["versions"].append((r.pk,code,version))
        person["items"].append(dict(stage=r,bib=bib,member=member,row=row,code=code))

    links = {}
    events = {k[0] for k in options}
    rosters = {(t.event_id,t.discipline,t.group):t for t in TeamRoster.objects.filter(event_id__in=events)}
    rows = Registration.objects.filter(event_id__in=events,removed=False,discipline="AE").order_by("pk")
    for row in rows:
        r = options.get((row.event_id,row.discipline,row.group))
        if r:
            add(r,row.code,row.name,row.unit,row.sex,row.bib,row.birth_year,(row.pk,row.revision),row=row)
    for key,r in options.items():
        if key in rosters:
            roster = rosters[key]
            for m in roster.members:
                add(r,m["athlete"],m["name"],m["unit"],m["gender"],m["bib"],m.get("birth_year"),
                    roster.version,member=m)
    for p in groups:
        p["ages"] = "、".join(dict.fromkeys(i["stage"].age_label for i in p["items"]))
        p["key"] = hashlib.sha256(json.dumps(p["versions"]).encode()).hexdigest()
    return sorted(groups,key=lambda p:(p["unit"],p["name"]))


def context(selection, params):
    options = scopes(selection.event.meeting)
    query = params.get("q","").strip()
    selected = params.get("item","")
    age = params.get("age","")
    allowed = {r.pk for r in options.values() if (not selected or selected==str(r.pk))
               and (not age or age==r.age_label)}
    all_people = people(options)
    matches = [p for p in all_people if p["stages"] & allowed
               and query.casefold() in " ".join([p["name"],p["unit"],*[i["bib"] for i in p["items"]]]).casefold()]
    return dict(meeting_pool=True,people=matches,total_people=len(all_people),query=query,
                all_items=options.values(),item_filter=selected,age_filter=age,
                ages=list(dict.fromkeys(r.age_label for r in options.values())))


def columns(options,legacy=False):
    yield "姓名", None
    yield "单位", None
    yield "性别", "男,女"
    yield "出生年份", None
    yield "号码布", None
    if not legacy:
        yield "组别", ",".join(dict.fromkeys(r.age_label for r in options.values()))
    for r in options.values():
        if r.discipline=="AE":
            yield r.label+"\n参赛", "是"
        else:
            yield r.label+"\n队号", None
            yield r.label+"\n位置", "左,右,替补" if r.discipline=="AES" else "1,2,3,替补"
            if r.discipline=="AET":
                yield r.label+"\n报队单位", None


def signature(meeting,options,legacy=False):
    return hashlib.sha256(json.dumps([meeting.pk,list(options),list(columns(options,legacy))]).encode()).hexdigest()


def template(meeting, options):
    book = Workbook()
    sheet = book.active
    sheet.title = "赛事运动员"
    sheet.freeze_panes = "G2"
    sheet.row_dimensions[1].height = 60
    for i,(title,choices) in enumerate(columns(options),1):
        col = get_column_letter(i)
        cell = sheet.cell(1,i,title)
        cell.data_type = "s"
        cell.font = Font(color="FFFFFF",bold=True)
        cell.alignment = Alignment(wrap_text=True,vertical="center",horizontal="center")
        cell.fill = PatternFill("solid",fgColor="002395" if i<=6 else "15488B")
        dim = sheet.column_dimensions[col]
        dim.width = [16,32,10,14,14,16][i-1] if i<=6 else 34
        dim.number_format = "@"
        if choices:
            rule = DataValidation(type="list",formula1=f'"{choices}"',allow_blank=True,showErrorMessage=True)
            sheet.add_data_validation(rule)
            rule.add(f"{col}2:{col}5001")
    guide = book.create_sheet("填写说明")
    guide.column_dimensions["A"].width = 22
    guide.column_dimensions["B"].width = 100
    guide.append(["赛事",meeting.title])
    guide["B1"].data_type = "s"
    guide.append(["基本信息","每人一行，必填姓名、实际单位、性别。出生年份和号码布选填。同名同单位请填不同号码布。"])
    guide.append(["组别","可选择对应组别，留空按已选小项自动识别。跨组参赛请留空。"])
    guide.append(["个人","参赛项选择“是”，不参赛留空。同一小项的预赛、决赛只填一次。"])
    guide.append(["混合团体","同队填写相同队号，位置选 1、2、3 或替补。联合队员填相同报队单位，留空用实际单位。"])
    guide.append(["双人","同一单位、性别的两人填写相同队号，分别选左、右。替补选替补。"])
    guide.append(["补录","空白小项不会撤销已有报名。资料更正请在运动员库修改。"])
    meta = book.create_sheet("适用赛事")
    meta.append([signature(meeting,options)])
    meta.sheet_state = "hidden"
    output = BytesIO()
    book.save(output)
    response = HttpResponse(output.getvalue(),content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"] = "attachment; filename*=UTF-8''"+reg.quote(meeting.title+"-运动员.xlsx")
    return response


def check_group(r,profile):
    if "age" in profile:
        from .directory import age_of
        age=age_of(r.group)
        if age and age!=profile["age"]:
            raise ValueError(f"{r.group} 组别不符")
    if reg.group_sex(r) and reg.group_sex(r)!=profile["sex"]:
        raise ValueError(f"{r.group} 性别不符")
    if profile["birth_year"] and profile["birth_year"]>r.event.date.year:
        raise ValueError("出生年份超过比赛年份")


def validate_team(r,members):
    reg.validate_members(members,r)
    data = StringIO()
    writer = csv.writer(data)
    writer.writerow(teams.COLUMNS)
    for m in members:
        writer.writerow([m[k] if k!="bib" or m[k] else m["athlete"] for k in teams.KEYS])
    teams.parse_members(data.getvalue(),r.discipline)


def import_book(file,meeting,options,user):
    if not file or file.size>2*1024*1024 or not file.name.lower().endswith(".xlsx"):
        raise ValueError("请选择不超过 2 MB 的赛事 Excel 模板")
    try:
        book = load_workbook(file,read_only=True)
    except KeyError as exc:
        raise ValueError("请使用完整的赛事工作簿") from exc
    try:
        if "适用赛事" not in book or "赛事运动员" not in book:
            raise ValueError("请使用赛事运动员模板")
        stamp = book["适用赛事"]["A1"].value
        legacy = stamp==signature(meeting,options,legacy=True)
        if not legacy and stamp!=signature(meeting,options):
            raise ValueError("赛事或小项已变化，请下载本赛事最新模板")
        sheet = book["赛事运动员"]
        header = tuple(label for label,_ in columns(options,legacy))
        if sheet.max_row>5001 or sheet.max_column!=len(header) or next(sheet.values,())!=header:
            raise ValueError("请保留原表头，名单不超过 5000 行")
        rows = list(sheet.iter_rows(min_row=2,values_only=True))
    finally:
        book.close()
    known = defaultdict(list)
    for p in people(options):
        known[p["name"],p["unit"],p["sex"]].append(p)
    seen = defaultdict(set)
    changes = {}
    for line,row in enumerate(rows,2):
        values = [str(v).strip() if v is not None else "" for v in row]
        if not any(values):
            continue
        try:
            profile = checked(Profile(dict(zip(Profile.base_fields,values))))
            bib = values[4]
            identity = (profile["name"],profile["unit"],profile["sex"])
            numbers = seen[identity]
            if numbers and (not bib or "" in numbers or bib in numbers):
                raise ValueError("名单重复，同名同单位请填写不同号码布")
            numbers.add(bib)
            matches = known[identity]
            if len(matches)>1:
                matches = [p for p in matches if bib and any(i["bib"]==bib for i in p["items"])]
                if len(matches)!=1:
                    raise ValueError("有多名同名运动员，请在库中核对号码布")
            existing = {i["stage"].pk:i for i in matches[0]["items"]} if matches else {}
            if matches and profile["birth_year"] and matches[0]["birth_year"] not in (None,profile["birth_year"]):
                raise ValueError("出生年份与库中不同，请在运动员库修改")
            code = next((i["code"] for i in existing.values() if len(i["code"])==32),uuid4().hex)
            age = None if legacy or not values[5] else age_label(values[5])
            fields = iter(values[5:] if legacy else values[6:])
            entered = False
            for r in options.values():
                mark = next(fields)
                slot = next(fields) if r.discipline!="AE" else ""
                owner = next(fields) if r.discipline=="AET" else ""
                if not (mark or slot or owner):
                    continue
                if age and age!=r.age_label:
                    raise ValueError(f"{r.label} 与所填组别不符")
                check_group(r,profile)
                entered = True
                previous = existing.get(r.pk)
                if previous and bib and previous["bib"] and previous["bib"]!=bib:
                    raise ValueError(f"{r.label} 已有其他号码布，请在小项中修改")
                number = previous["bib"] if previous and previous["bib"] else bib
                if r.discipline=="AE":
                    if mark!="是":
                        raise ValueError(f"{r.label} 参赛列请选择是或留空")
                    if previous:
                        continue
                    instance = Registration(event=r.event,discipline="AE",group=r.group,code=code)
                    form = reg.AthleteForm(dict(profile,bib=number),r=r,instance=instance)
                    checked(form)
                    reg.save_person(form,user)
                else:
                    data = dict(team=mark,slot=slot,owner=owner or profile["unit"],gender=profile["sex"],
                                name=profile["name"],unit=profile["unit"],bib=number)
                    member = checked(reg.MemberForm(data,r=r))
                    if previous:
                        if any(previous["member"][k]!=v for k,v in member.items()):
                            raise ValueError(f"{r.label} 已有不同组队记录，请在小项中修改")
                        continue
                    if r.pk not in changes:
                        changes[r.pk] = (r,reg.roster_for_edit(r))
                    changes[r.pk][1].members.append(dict(member,athlete=code,birth_year=profile["birth_year"]))
            if not entered:
                raise ValueError("请至少选择一个小项")
        except ValueError as exc:
            raise ValueError(f"第 {line} 行 · {exc}") from exc
    if not seen:
        raise ValueError("名单为空")
    for r,updated in changes.values():
        validate_team(r,updated.members)
        reg.save_members(r,reg.roster_for_edit(r),updated.members,user)


def update_person(params,options,user):
    person = next((p for p in people(options) if p["key"]==params.get("person")),None)
    if not person:
        raise ValueError("名单已更新，请刷新后重试")
    profile = checked(Profile(params))
    for item in person["items"]:
        r = item["stage"]
        check_group(r,profile)
        if item["row"]:
            row = item["row"]
            form = reg.AthleteForm(dict(profile,bib=row.bib,seed=row.seed,fis=row.fis),instance=row,r=r)
            checked(form)
            reg.save_person(form,user)
        else:
            roster = reg.roster_for_edit(r)
            members = [m.copy() for m in roster.members]
            member = next(m for m in members if m["athlete"]==item["code"])
            member.update(name=profile["name"],unit=profile["unit"],gender=profile["sex"],birth_year=profile["birth_year"])
            if r.discipline=="AES" and profile["unit"]!=member["owner"]:
                raise ValueError("双人组合须同单位，请先在小项中调整组合")
            validate_team(r,members)
            reg.save_members(r,roster,members,user)


@staff_member_required
@require_http_methods(["GET","POST"])
def manage(request,pk,download=False):
    if not request.user.is_superuser:
        return HttpResponse(status=403)
    stage = get_object_or_404(Round,pk=pk,event__meeting__isnull=False,event__archived=False)
    try:
        with transaction.atomic():
            meet = Meeting.objects.select_for_update().get(pk=stage.event.meeting_id)
            if meet.athletes is not None:
                if download and request.method=="GET":
                    return redirect(f"/meet/{meet.pk}/pool/template/")
                return HttpResponse("请在赛事运动员库管理名单",status=400)
            list(Event.objects.select_for_update().filter(meeting=meet).order_by("pk"))
            options = scopes(meet)
            if download and request.method=="GET":
                return template(meet,options)
            if request.method!="POST" or download:
                return HttpResponse(status=405)
            if "person" in request.POST:
                update_person(request.POST,options,request.user)
            else:
                import_book(request.FILES.get("file"),meet,options,request.user)
    except ValueError as exc:
        return HttpResponseBadRequest(str(exc))
    except (BadZipFile,InvalidFileException,ParseError):
        return HttpResponseBadRequest("工作簿损坏，请使用本赛事模板")
    return redirect(f"/?page=entries&round={pk}")
