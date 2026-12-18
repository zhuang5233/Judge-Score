from io import BytesIO
import json
from django.contrib.admin.views.decorators import staff_member_required
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.http import HttpResponse, FileResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.views.decorators.http import require_POST
from . import meeting_staff
from .models import Meeting, Event, VenueMeasure, ReportBook
from .setup import EventForm
from .workspace import NAV,meeting_round
from .printing import print_events
from .course_forms import CourseForm,Kickers,kicker_initial

KINDS={"AE":"个人","AET":"混合团体","AES":"双人同步"}
FORMATS={"each":"逐轮分别录取","best":"阶段内多跳取优","sum":"多轮累计","custom":"自定义阶段组合"}

def apply_course(event,rows):
    locked=Event.objects.select_for_update().get(pk=event.pk)
    if locked.archived:Event.objects.filter(pk=event.pk).update(archived=False)
    event.venuemeasure_set.all().delete()
    VenueMeasure.objects.bulk_create([VenueMeasure(event=event,**row) for row in rows])
    if locked.archived:Event.objects.filter(pk=event.pk).update(archived=True)

@staff_member_required
@transaction.atomic
def meeting(request,pk=None):
    if not request.user.is_superuser: return HttpResponse(status=403)
    m=get_object_or_404(Meeting.objects.select_for_update(),pk=pk) if pk else Meeting(age_groups=[],athletes={})
    op=request.POST.get("op")
    form=EventForm(request.POST if op=="save" else None,initial={**m.details,"title":m.title})
    data=request.POST if op=="save" else None
    course_form=CourseForm(data,course=m.course)
    kickers=Kickers(data,initial=kicker_initial(m.course),prefix="kickers")
    staff_data=data if data is not None and "people-TOTAL_FORMS" in data else None
    staff=meeting_staff.Staff(staff_data, initial=meeting_staff.roster(m), prefix="people")
    if request.method=="POST":
        if str(m.revision)!=request.POST.get("revision"):return HttpResponse("赛事资料已更新，请刷新",status=409)
        if op=="add" and pk:
            kind=request.POST.get("kind")
            mode=request.POST.get("format")
            title=request.POST.get("name","").strip() or m.title+" · "+KINDS.get(kind,"")
            if kind not in KINDS or mode not in FORMATS or len(title)>160:return HttpResponse("比赛设置无效",status=400)
            event=Event.objects.create(meeting=m,kind=kind,format_name=mode,title=title,**m.details)
            apply_course(event,m.course)
            m.revision+=1
            m.save(update_fields=["revision"])
            meeting_staff.seed(event,m)
            if request.POST.get("copy"):
                source=get_object_or_404(Event,pk=request.POST["copy"],kind=kind)
                for stage in source.round_set.order_by("pk"):
                    stage.pk=None;stage.event=event;stage.paused=False;stage.phase="准备"
                    stage.start_time=stage.end_time=stage.measured_at=None
                    stage.result_overrides={}
                    stage.save()
                if m.age_groups is not None:
                    from .directory import age_of
                    for group in event.round_set.values_list("group",flat=True):
                        age=age_of(group)
                        if age and age not in m.age_groups:
                            m.age_groups.append(age)
                    m.save(update_fields=["age_groups"])
                from .rule_editions import save_edition,current
                save_edition(event,[],current(event),request.user,"复制自 "+source.title)
            return redirect(f"/setup/event/{event.pk}/")
        if op=="save" and form.is_valid():
            valid_course=course_form.is_valid()
            valid_kickers=kickers.is_valid()
            valid_staff=not staff.is_bound or staff.is_valid()
            if valid_course and valid_kickers and valid_staff:
                rows=course_form.course_rows()+[{key:row[key] for key in ("section","length","height","slope")} for row in kickers.cleaned_data if row and not row.get("DELETE")]
                m.title=form.cleaned_data["title"]
                m.details=json.loads(json.dumps({k:v for k,v in form.cleaned_data.items() if k!="title"},cls=DjangoJSONEncoder))
                m.course=json.loads(json.dumps(rows,cls=DjangoJSONEncoder))
                changes=list(staff.changes()) if staff.is_bound else []
                if staff.is_bound:
                    m.officials=[person for _,person in changes if person is not None]
                m.revision+=1
                m.save()
                m.event_set.update(**m.details)
                for e in m.event_set.order_by('pk'):
                    apply_course(e,m.course)
                    if changes and not e.archived:
                        meeting_staff.apply(e,changes)
                tab=request.GET.get("tab")
                return redirect(f"/meet/{m.pk}/"+(f"?tab={tab}" if tab in ("staff","course") else ""))
    from .directory import TABS
    tab=request.GET.get("tab","info")
    return render(request,"competition/meeting.html",dict(m=m,selection=meeting_round(m),tab=tab,meeting_tabs=TABS,form=form,course_form=course_form,kickers=kickers,staff=staff,kinds=KINDS,modes=FORMATS,templates=Event.objects.exclude(kind="").order_by("-date"),nav=NAV,page="library"))

@staff_member_required
@require_POST
@transaction.atomic
def switch(request,pk):
    from .run_state import control
    return control(request,pk)

def book_projects(scope):
    from .report_center import catalog
    projects=[]
    for event in scope.filter(archived=False).order_by("pk"):
        items=[]
        for discipline in event.round_set.values_list("discipline",flat=True).order_by("discipline").distinct():
            selection=event.round_set.filter(discipline=discipline).first()
            for item in catalog(selection,include_starts=False):
                if not item["available"]:continue
                stage=item["round"]
                latest=stage.bulletin_set.order_by("-version").first()
                if latest.content["complete"] and not stage.attempt_set.exclude(status="已公布").exists():
                    items.append(item)
        projects.append((event,items))
    return projects


@staff_member_required
def combined(request,pk):
    scope=print_events(request.user)
    from pypdf import PdfWriter
    m=get_object_or_404(Meeting,pk=pk,pk__in=scope.values("meeting_id"))
    if "project" in request.GET:
        from .report_center import document,render_document
        ids=request.GET.getlist("project")
        if not ids or any(not v.isascii() or not v.isdecimal() or len(v)>18 for v in ids):
            return HttpResponse("比赛项目无效",status=400)
        projects=book_projects(scope.filter(meeting=m,pk__in=ids))
        if len(projects)!=len(ids) or any(not items for _,items in projects):
            return HttpResponse("所选比赛没有可汇编的完整成绩，请刷新后重选",status=400)
        writer=PdfWriter()
        for event,items in projects:
            parent=writer.add_outline_item(event.title,len(writer.pages))
            for item in items:
                context=document(item["round"],item["kind"])
                if not context["complete"]:
                    return HttpResponse("成绩已更新，请刷新后重选",status=409)
                writer.add_outline_item(item["label"],len(writer.pages),parent=parent)
                writer.append(BytesIO(render_document(context)),import_outline=False)
        return combined_pdf(writer,m)
    ids=[value for value in request.GET.getlist("edition") if value]
    if any(not value.isdecimal() for value in ids):return HttpResponse("成绩册版号无效",status=400)
    books=list(ReportBook.objects.filter(event__in=scope,event__meeting=m,pk__in=ids).select_related("event").order_by("event_id"))
    if not books or len(ids)!=len(books) or len({b.event_id for b in books})!=len(books): return HttpResponse("每场选择一个已发布版本",status=400)
    writer=PdfWriter()
    for b in books:writer.append(BytesIO(bytes(b.payload)),outline_item=f"{b.event.title} v{b.version}")
    return combined_pdf(writer,m)


def combined_pdf(writer,m):
    output=BytesIO();writer.write(output);output.seek(0)
    response=FileResponse(output,content_type="application/pdf",filename=f"{m.title}-成绩册.pdf")
    response["Cache-Control"]="no-store, private"
    return response
