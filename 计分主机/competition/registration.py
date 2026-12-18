import csv
import hashlib
import json
from io import BytesIO, StringIO
from urllib.parse import quote
from uuid import uuid4
from zipfile import BadZipFile

from django import forms
from django.contrib.admin.views.decorators import staff_member_required
from django.db import transaction
from django.db.models import F, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from . import teams
from .models import Attempt, Event, Record, Registration, Round, TeamRoster

COLUMNS = {"姓名":"name", "单位":"unit", "性别":"sex", "号码布":"bib",
           "报名种子序":"seed", "FIS编号":"fis", "出生年份":"birth_year"}
TEAM_COLUMNS = {label:key for label,key in zip(teams.COLUMNS, teams.KEYS) if key!="athlete"}


def entries(r):
    return Registration.objects.filter(event_id=r.event_id, discipline=r.discipline, group=r.group, removed=False)


def scope(r):
    return f"{r.event.title} · {r.get_discipline_display()} · {r.group}"


def group_sex(r):
    if r.discipline != "AET":
        if r.group.startswith("女子"): return "女"
        if r.group.startswith("男子"): return "男"
    return ""


def roster_page(r):
    return redirect(f"/?page=entries&round={r.pk}")


def lock_group(pk):
    r = get_object_or_404(Round.objects.select_related("event"), pk=pk)
    Event.objects.select_for_update().get(pk=r.event_id)
    if r.event.meeting_id and r.event.meeting.athletes is not None:
        raise Http404("请通过赛事运动员库和小项设置管理名单")
    return r


def in_use(r, bib, registration=None, legacy_identity=None):
    if not bib: return False
    attempts = Attempt.objects.filter(round__event_id=r.event_id, round__discipline=r.discipline, round__group=r.group, bib=bib).exclude(status="取消编排")
    if registration and registration.pk: attempts = attempts.exclude(registration=registration)
    if legacy_identity: attempts=attempts.exclude(registration__isnull=True, **legacy_identity)
    return attempts.exists()


class AthleteForm(forms.ModelForm):
    class Meta:
        model = Registration
        fields = tuple(COLUMNS.values())
        labels = {"name":"姓名", "unit":"单位"}

    def __init__(self, *args, r, **kwargs):
        super().__init__(*args, **kwargs)
        self.r = r
        self.fields["sex"].choices = [("", "选填"), ("男","男"), ("女","女")]

    def clean(self):
        data = super().clean()
        sex = group_sex(self.r)
        if sex and data.get("sex") and data["sex"] != sex:
            self.add_error("sex", "性别与所选小项不符")
        elif sex: data["sex"] = sex
        existing = entries(self.r).exclude(pk=self.instance.pk)
        if data.get("bib") and existing.filter(bib=data["bib"]).exists():
            self.add_error("bib","本小项已使用")
        bib = data.get("bib")
        if bib != self.instance.bib and in_use(self.r, bib, self.instance, {"name":data.get("name"),"unit":data.get("unit")}):
            self.add_error("bib","此号码已用于本小项的其他出场记录")
        if self.instance.pk and self.instance.bib and not bib and Attempt.objects.filter(registration=self.instance).exclude(status="就绪").exists():
            self.add_error("bib","已有比赛记录，请填写有效号码布")
        return data


def drop_pending(row, user):
    pending=Q(status="就绪") | Q(status="收分中",round__event__meeting__isnull=False,start_snapshot={},scorecard__isnull=True)
    for a in Attempt.objects.select_for_update(of=("self",)).filter(pending,registration=row):
        a.status = "取消编排"
        a.revision += 1
        a.save(update_fields=["status","revision"])
        Record.objects.create(attempt=a, operator=user, note="运动员名单调整 · 撤出待发队列")


def remove_registration(row, user):
    drop_pending(row, user)
    row.removed = True
    row.revision += 1
    row.save(update_fields=["removed","revision"])


def save_person(form, user):
    from .declarations import sync_entry
    row = form.save(commit=False)
    if row.pk: row.revision += 1
    if not row.code: row.code = uuid4().hex
    if not row.pool_key or not row.pk:
        row.status = "已确认"
    row.save()
    if not row.bib: drop_pending(row,user)
    if row.bib:
        Attempt.objects.filter(round__event_id=row.event_id,round__discipline=row.discipline,round__group=row.group,
                               registration__isnull=True,bib=row.bib,name=row.name,unit=row.unit).update(registration=row)
    sync_entry(row,user)


class MemberForm(forms.Form):
    team = forms.CharField(label="队号／组合主号",max_length=20)
    owner = forms.CharField(label="报队单位",max_length=100)
    slot = forms.ChoiceField(label="位置")
    name = forms.CharField(label="姓名",max_length=59)
    unit = forms.CharField(label="实际单位",max_length=100)
    gender = forms.ChoiceField(label="性别",choices=[("女","女"),("男","男")])
    bib = forms.CharField(label="个人号码布",max_length=20,required=False)

    def __init__(self, *args, r, **kwargs):
        super().__init__(*args, **kwargs)
        slots = ["1","2","3","替补"] if r.discipline=="AET" else ["左","右","替补"]
        self.fields["slot"].choices = [(x,x) for x in slots]
        if group_sex(r): self.fields["gender"].choices = [(group_sex(r),group_sex(r))]


def validate_members(members, r):
    seen = set()
    numbers = set()
    positions = set()
    owners = {}
    for m in members:
        if m["athlete"] in seen: raise ValueError(f'{m["athlete"]} 在本小项重复')
        seen.add(m["athlete"])
        if m["bib"] and m["bib"] in numbers: raise ValueError(f'{m["bib"]} 号在本小项重复')
        if m["bib"]: numbers.add(m["bib"])
        position = (m["team"], m["slot"])
        if m["slot"] != "替补" and position in positions: raise ValueError(f'{m["team"]} 队的 {m["slot"]} 位重复')
        positions.add(position)
        if owners.setdefault(m["team"],m["owner"]) != m["owner"]: raise ValueError(f'{m["team"]} 队的报队单位不一致')


def check_team_name(stage, owner, name, members, proposals, *, editing=None, confirming=None):
    from .models import TeamRoster
    if not name or len(name)>100 or not name.isprintable():
        raise ValueError("请填写参赛队名，最多 100 字")
    names=set()
    entered=set()
    def reserve(label):
        if label:
            names.add(label.strip().casefold())
    for m in members:
        if m["team"]==editing:continue
        reserve(m.get("team_name") or m["owner"])
        if m["owner"]==owner:entered.add(m["team"])
    for other in TeamRoster.objects.filter(event=stage.event,discipline="AET").exclude(group=stage.group):
        for m in other.members:reserve(m.get("team_name") or m["owner"])
    stages=set(Round.objects.filter(event=stage.event,group=stage.group,discipline="AET").values_list("pk",flat=True))
    pending=[]
    for key,proposal in proposals.items():
        if key==confirming or "已拒绝" in proposal["invites"].values():continue
        reserve(proposal.get("team_name") or proposal["owner"])
        if proposal["stage"] in stages and proposal["owner"]==owner:pending.append(proposal)
    if name.casefold() in names:
        raise ValueError("本场参赛队名重复，请更换名称")
    if len(entered)+len(pending)>=2:
        raise ValueError("本单位已报满两队")
    return pending


def team_units(members, r):
    by_team = {}
    for m in members:
        if m["slot"] != "替补": by_team.setdefault(m["team"],{})[m["slot"]] = m
    units = {}
    for team, slots in by_team.items():
        if r.discipline == "AES":
            if "左" in slots and "右" in slots:
                left, right = slots["左"], slots["右"]
                units[team] = dict(name=left["name"]+"、"+right["name"], bib="" if team.startswith("待编-") else team, unit=left["owner"], sex=left["gender"])
        else:
            for m in slots.values():
                units[m["athlete"]] = dict(name=m["name"], bib=m["bib"], unit=m["unit"], sex=m["gender"])
    return units


def save_members(r, roster, members, user):
    from .declarations import sync_entry
    validate_members(members,r)
    before = team_units(roster.members,r)
    after = team_units(members,r)
    current = {row.code:row for row in entries(r)}
    by_code = {m["athlete"]:m for m in members}
    for code in before.keys()-after.keys():
        row=current.pop(code,None)
        old=before[code]
        if row is None and old["bib"]:
            # Early releases imported team start lists without linking their registrations.
            legacy=Attempt.objects.filter(round__event_id=r.event_id,round__discipline=r.discipline,round__group=r.group,
                                          registration__isnull=True,bib=old["bib"],unit=old["unit"])
            if r.discipline=="AET": legacy=legacy.filter(name=old["name"])
            if legacy.exists():
                row=Registration.objects.create(event=r.event,discipline=r.discipline,group=r.group,code=code,removed=True,**old)
                legacy.update(registration=row)
        if row: remove_registration(row,user)
    # Store members first so that the start-list projection uses the new team and slot.
    roster.members = members
    roster.version += 1
    roster.editor = user
    roster.save()
    for code, fields in after.items():
        row = current.get(code)
        if row and all(getattr(row,k)==v for k,v in fields.items()) and before.get(code)==fields:
            if r.discipline=="AES": continue
            m=by_code[code]
            if not Attempt.objects.filter(registration=row,status="就绪").exclude(team=m["team"],member=int(m["slot"])).exists(): continue
        old_fields=before.get(code,fields)
        identity={"unit":old_fields["unit"]}
        if r.discipline=="AET": identity.update(name=old_fields["name"],team=by_code[code]["team"])
        if entries(r).exclude(pk=row.pk if row else None).exclude(bib="").filter(bib=fields["bib"]).exists() or in_use(r,fields["bib"],row,identity):
            raise ValueError(f'{fields["bib"]} 号已有其他参赛记录')
        if row is None: row = Registration(event=r.event,discipline=r.discipline,group=r.group,code=code)
        for k,v in fields.items(): setattr(row,k,v)
        row.status = "已确认"
        row.revision += 1
        row.save()
        if row.bib:
            Attempt.objects.filter(round__event_id=r.event_id,round__discipline=r.discipline,round__group=r.group,
                                   bib=old_fields["bib"],registration__isnull=True,**identity).update(registration=row)
        if not row.bib: drop_pending(row,user)
        if r.discipline=="AET":
            m=by_code[code]
            Attempt.objects.filter(registration=row,status="就绪").exclude(team=m["team"],member=int(m["slot"])).update(team=m["team"],member=int(m["slot"]),revision=F("revision")+1)
        sync_entry(row,user)


def roster_for_edit(r):
    return teams.roster_for(r) or TeamRoster(event=r.event,group=r.group,discipline=r.discipline,members=[])


def member_key(r, code):
    identity=json.dumps([r.event_id,r.discipline,r.group,code],ensure_ascii=False)
    return hashlib.sha256(identity.encode()).hexdigest()


def member_index(r, roster, entry):
    if entry is None: return None
    for i,m in enumerate(roster.members):
        if member_key(r,m["athlete"])==entry: return i
    raise Http404


@staff_member_required
@transaction.atomic
def edit(request, pk, entry=None, member=False):
    if not request.user.is_superuser: return HttpResponse(status=403)
    r = lock_group(pk)
    data = request.POST if request.method=="POST" else None
    if member or (r.discipline!="AE" and entry is None):
        if r.discipline=="AE": raise Http404
        roster = roster_for_edit(r)
        index = member_index(r,roster,entry)
        revision = roster.version
        form = MemberForm(data,r=r,initial=roster.members[index] if index is not None else {})
    else:
        row = get_object_or_404(entries(r),pk=entry) if entry else Registration(event=r.event,discipline=r.discipline,group=r.group)
        if r.discipline!="AE" and row.code in team_units(roster_for_edit(r).members,r): raise Http404
        revision = row.revision
        form = AthleteForm(data,r=r,instance=row)
    if data is not None:
        if (entry or isinstance(form,MemberForm)) and data.get("revision")!=str(revision): return HttpResponse("名单已更新，请刷新后再保存",status=409)
        if form.is_valid():
            try:
                with transaction.atomic():
                    if isinstance(form, MemberForm):
                        members = list(roster.members)
                        identity = uuid4().hex if index is None else members[index]["athlete"]
                        person = dict(form.cleaned_data, athlete=identity)
                        if index is None: members.append(person)
                        else: members[index] = {**members[index], **person}
                        save_members(r,roster,members,request.user)
                    else: save_person(form,request.user)
                return roster_page(r)
            except ValueError as exc: form.add_error(None,str(exc))
    return render(request,"competition/registration.html",dict(r=r,scope=scope(r),form=form,revision=revision,editing=bool(entry)))


@staff_member_required
@require_POST
@transaction.atomic
def remove(request, pk, entry, member=False):
    if not request.user.is_superuser: return HttpResponse(status=403)
    r = lock_group(pk)
    if member:
        if r.discipline=="AE": raise Http404
        roster = roster_for_edit(r)
        index = member_index(r,roster,entry)
        if request.POST.get("revision")!=str(roster.version): return HttpResponse("名单已更新，请刷新后再删除",status=409)
        try:
            with transaction.atomic():
                save_members(r,roster,[m for i,m in enumerate(roster.members) if i!=index],request.user)
        except ValueError as exc: return HttpResponse(str(exc),status=400)
    else:
        row = get_object_or_404(entries(r),pk=entry)
        if r.discipline!="AE" and row.code in team_units(roster_for_edit(r).members,r): raise Http404
        if request.POST.get("revision")!=str(row.revision): return HttpResponse("名单已更新，请刷新后再删除",status=409)
        remove_registration(row,request.user)
    return roster_page(r)


@staff_member_required
def template(request, pk, candidate=False):
    if not request.user.is_superuser: return HttpResponse(status=403)
    r = get_object_or_404(Round,pk=pk)
    columns = COLUMNS if candidate or r.discipline=="AE" else TEAM_COLUMNS
    book = Workbook()
    sheet = book.active
    sheet.title = "运动员名单"
    sheet.append(list(columns))
    for i,cell in enumerate(sheet[1],1):
        cell.fill = PatternFill("solid",fgColor="15294C")
        cell.font = Font(color="FFFFFF",bold=True)
        col = sheet.column_dimensions[get_column_letter(i)]
        col.width = 24
        col.number_format = "@"
    sheet.freeze_panes = "A2"
    notes = book.create_sheet("填写说明")
    notes.column_dimensions["A"].width = 90
    if candidate:
        notes.append([scope(r)])
        notes.append(["请填写姓名、单位、性别及号码布。候选名单用于本组公网组队。"])
    else:
        for note in (scope(r),"每行一名运动员。同一小项按姓名、单位及号码布匹配已有运动员。相同姓名和单位的运动员请使用不同号码布。","号码布可以留空，在运动员管理中统一编排。", "个人必填姓名、单位。" if r.discipline=="AE" else "除个人号码外，各列均需填写。混团位置填 1、2、3 或替补，双人位置填左、右或替补。"):
            notes.append([note])
    meta=book.create_sheet("适用小项")
    meta.append([str(r.event_id),"WEB" if candidate else r.discipline,r.group])
    meta.sheet_state="hidden"
    buf=BytesIO()
    book.save(buf)
    response=HttpResponse(buf.getvalue(),content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"]="attachment; filename*=UTF-8''"+quote(scope(r)+"-运动员导入模板.xlsx",safe="")
    return response


def parse_file(upload,r):
    if upload.size>2*1024*1024: raise ValueError("文件上限 2 MiB")
    if upload.name.lower().endswith(".xlsx"):
        book=load_workbook(upload,read_only=True,data_only=True)
        try:
            if "适用小项" in book and tuple(next(book["适用小项"].values,()))!=(str(r.event_id),r.discipline,r.group):
                raise ValueError("模板属于其他小项，请切换到对应小项或下载当前模板")
            sheet=book["运动员名单"] if "运动员名单" in book else book.active
            if (sheet.max_row or 0)>5001 or (sheet.max_column or 0)>30: raise ValueError("文件超过名单范围")
            rows=list(sheet.values)
        finally: book.close()
    elif upload.name.lower().endswith(".csv"): rows=list(csv.reader(StringIO(upload.read().decode("utf-8-sig"))))
    else: raise ValueError("请选择 XLSX 或 UTF-8 CSV")
    if not rows or len(rows)>5001: raise ValueError("文件为空或超过 5000 行")
    header=[str(x).strip() for x in rows[0]]
    individual=r.discipline in ("AE","WEB")
    columns={**COLUMNS,"编号":"code"} if individual else {**TEAM_COLUMNS,"报名编号":"athlete"}
    required={"姓名","单位","性别","号码布"} if r.discipline=="WEB" else {"姓名","单位"} if individual else set(TEAM_COLUMNS)-{"号码"}
    if not required<=set(header) or set(header)-columns.keys() or len(header)!=len(set(header)):
        raise ValueError("表头与当前小项不符，请下载当前小项的模板")
    result=[]
    for n,row in enumerate(rows[1:],2):
        if not any(x not in (None,"") for x in row): continue
        if len(row)>len(header): raise ValueError(f"第 {n} 行超出表头列数")
        result.append((n,{columns[h]:str(v).strip() if v is not None else "" for h,v in zip(header,row)}))
    if not result: raise ValueError("没有可导入的运动员")
    return result


def match_roster(rows, bib, number):
    if bib:
        exact = [row for row in rows if number(row)==bib]
        rows = exact or [row for row in rows if not number(row)]
    if len(rows)>1:
        raise ValueError("本小项存在同名同单位运动员，请填写对应号码布")
    return rows[0] if rows else None


def matching_person(r,data):
    roster=entries(r)
    if data.get("code"):
        return roster.filter(code=data["code"]).first()
    rows=list(roster.filter(name=data.get("name"),unit=data.get("unit")))
    if data.get("sex"):
        rows=[row for row in rows if not row.sex or row.sex==data["sex"]]
    return match_roster(rows,data.get("bib"),lambda row:row.bib)


def matching_member(members,data):
    fields=("team","slot","name","unit","gender")
    rows=[row for row in members if all(row[k]==data.get(k) for k in fields)]
    return match_roster(rows,data.get("bib"),lambda row:row["bib"])


@staff_member_required
@require_POST
@transaction.atomic
def upload(request,pk):
    if not request.user.is_superuser: return HttpResponse(status=403)
    r=lock_group(pk)
    if request.POST.get("mode")=="qual": return HttpResponse("此入口只接受运动员名单",status=400)
    key=f"athletes-upload-{pk}"
    confirm=request.POST.get("confirm")=="1"
    batch=request.session.pop(key,None)
    if confirm and not batch: return HttpResponse("预览已失效，请重新上传",status=409)
    try:
        raw=batch["rows"] if confirm else parse_file(request.FILES["file"],r)
        roster=roster_for_edit(r)
        team=r.discipline!="AE"
        members={m["athlete"]:m for m in roster.members}
        original_members=members.copy()
        versions={"roster":roster.version} if team else {}
        seen=set()
        numbers=set()
        preview=[]
        forms_to_save=[]
        errors=[]
        for line,data in raw:
            try:
                legacy_code=data.get("athlete" if team else "code","")
                bib=data.get("bib","")
                existing=None
                if team:
                    existing=original_members.get(legacy_code) if legacy_code else matching_member(original_members.values(),data)
                    fields={**(existing or {}),**data}
                    if existing and not bib: fields["bib"]=existing["bib"]
                    form=MemberForm(fields,r=r)
                    code=existing["athlete"] if existing else (legacy_code or uuid4().hex)
                    if len(code)>50: raise ValueError("旧名单内部标识过长")
                else:
                    existing=matching_person(r,data)
                    versions[str(line)]=[existing.pk,existing.revision] if existing else None
                    fields={k:getattr(existing,k) for k in COLUMNS.values()} if existing else {}
                    fields.update(data)
                    if existing and not bib: fields["bib"]=existing.bib
                    code=existing.code if existing else (legacy_code or uuid4().hex)
                    if len(code)>50: raise ValueError("旧名单内部标识过长")
                    form=AthleteForm(fields,r=r,instance=existing or Registration(event=r.event,discipline=r.discipline,group=r.group,code=code))
                identity=(data.get("team"),data.get("slot"),data.get("name"),data.get("unit"),bib)
                if code in seen or (not legacy_code and identity in seen): raise ValueError("文件中运动员重复，同名同单位请填写不同号码布")
                seen.update((code,identity))
                if not form.is_valid(): raise ValueError("；".join(f"{form.fields[k].label if k in form.fields else ''} {' '.join(v)}" for k,v in form.errors.items()))
                values=form.cleaned_data
                bib=values.get("bib")
                if bib and bib in numbers: raise ValueError("文件中号码布重复")
                numbers.add(bib)
                if team: members[code]=dict(values,athlete=code)
                else: forms_to_save.append(form)
                preview.append((line,dict(name=values["name"],unit=values["unit"],bib=bib,team=values.get("team"),match="更新" if existing else "新增")))
            except ValueError as exc: errors.append(f"第 {line} 行：{exc}")
        if team: validate_members(members.values(),r)
        if confirm and batch["versions"]!=versions: return HttpResponse("预览后名单已变更，请重新上传",status=409)
        if not errors:
            if confirm:
                with transaction.atomic():
                    if team: save_members(r,roster,list(members.values()),request.user)
                    else:
                        for form in forms_to_save: save_person(form,request.user)
                return roster_page(r)
            request.session[key]={"rows":raw,"versions":versions}
        return render(request,"competition/registration.html",dict(r=r,scope=scope(r),items=preview,errors=errors))
    except (BadZipFile,ValueError,UnicodeError,KeyError,OSError) as exc: return HttpResponse(str(exc),status=400)
