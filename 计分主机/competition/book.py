from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpResponse
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.utils.http import content_disposition_header
from django.shortcuts import get_object_or_404
from .models import Event,Attempt,ReportBook

def pdf_response(payload,name):
    response=HttpResponse(bytes(payload),content_type="application/pdf")
    response["Content-Disposition"]=content_disposition_header(False,name+'.pdf')
    return response

@staff_member_required
@xframe_options_sameorigin
def frozen_book(request,pk):
    from .printing import print_events, secretary_device
    from .views import role
    from .pairing import scoped_rounds
    from .models import Round
    if secretary_device(request.user):
        book=get_object_or_404(ReportBook,pk=pk,event__in=print_events(request.user))
    else:
        if role(request.user) not in ("管理员","播报员","裁判长"): return HttpResponse(status=403)
        book=get_object_or_404(ReportBook,pk=pk,event_id__in=scoped_rounds(request.user,Round.objects.all()).values("event_id"))
    name=book.manifest["filename"] if "filename" in book.manifest else book.manifest["title"]+f"_v{book.version}" if "title" in book.manifest else f"book-{book.event_id}-v{book.version}"
    response=pdf_response(book.payload,name)
    response["Cache-Control"]="no-store, private"
    return response

@staff_member_required
def assemble(request,pk):
    from .report_center import catalog,output
    if not request.user.is_superuser:return HttpResponse(status=403)
    event=get_object_or_404(Event,pk=pk)
    rounds=list(event.round_set.order_by("pk"))
    if not rounds:return HttpResponse("请先登记轮次",status=409)
    items=[]
    for discipline in dict.fromkeys(r.discipline for r in rounds):
        items.extend(catalog(next(r for r in rounds if r.discipline==discipline)))
    if request.method=="POST" and not request.POST.getlist("doc"):
        from .ranking import skipped_qualifier
        for r in rounds:
            if skipped_qualifier(r):continue
            latest=r.bulletin_set.order_by("-version").first()
            if not r.startlist_set.exists() or not latest or not latest.content.get("complete") or Attempt.objects.filter(round=r).exclude(status="已公布").exists():
                return HttpResponse(r.group+" "+r.name+" 尚未完整公布，可在成绩册页单独选择已完成的表单",status=409)
    if request.method=="POST":
        request.POST=request.POST.copy()
        if not request.POST.getlist("doc"):request.POST.setlist("doc",[item["key"] for item in items if item["available"]])
        request.POST["op"]="publish"
    else:
        request.GET=request.GET.copy()
        if not request.GET.getlist("doc"):request.GET.setlist("doc",[item["key"] for item in items if item["available"]])
    return output(request,pk)
