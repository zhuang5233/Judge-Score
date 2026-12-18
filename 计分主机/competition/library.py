import base64
import hashlib
import json
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import get_user_model
from django.core import signing
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction, DatabaseError
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_POST
from .models import (Meeting, Declaration, DeclarationChange, Event, Round, Official, VenueMeasure, TeamRoster, Attempt, Scorecard,
                     Record, SeatReview, Bulletin,CertificateTemplate, StartList, PublishedFile, Advancement,RuleEdition,ReportBook,Registration,RoundOfficial)

# Ordering matters for FK remapping. Device tickets and account credentials are host-local.
SCOPE = {
    Meeting:"event__pk", Event:"pk", CertificateTemplate:"event_id", Registration:"event_id", RuleEdition:"event_id", ReportBook:"event_id", Official:"event_id", VenueMeasure:"event_id", Round:"event_id", RoundOfficial:"round__event_id", TeamRoster:"event_id",
    Declaration:"round__event_id", DeclarationChange:"declaration__round__event_id", Attempt:"round__event_id", Scorecard:"attempt__round__event_id", Record:"attempt__round__event_id",
    SeatReview:"attempt__round__event_id", Bulletin:"round__event_id", StartList:"round__event_id",
    PublishedFile:"bulletin__round__event_id", Advancement:"source__event_id",
}
FORMAT="aerial-event-library-1"
MAX_BYTES=96*1024*1024
USER=get_user_model()

def snapshot(event):
    tables={}
    for model,lookup in SCOPE.items():
        rows=[]
        for obj in model._base_manager.filter(**{lookup:event.pk}).order_by("pk"):
            row={}
            for field in model._meta.fields:
                value=getattr(obj,field.attname)
                if value is not None and field.related_model is USER:
                    value=getattr(obj,field.name).get_username()
                if isinstance(value,(bytes,memoryview)):
                    value=base64.b64encode(value).decode("ascii")
                row[field.name]=value
            rows.append(row)
        tables[model._meta.model_name]=rows
    return tables

def encrypted(raw,password,encrypt):
    if not password or len(password)>256: raise ValueError("请填写归档密码（最多 256 字）")
    statement=("SELECT pgp_sym_encrypt_bytea(%s,%s,'cipher-algo=aes256,compress-algo=0,s2k-count=253952')"
               if encrypt else "SELECT pgp_sym_decrypt_bytea(%s,%s)")
    with connection.cursor() as cursor:
        cursor.execute(statement,[raw,password])
        return bytes(cursor.fetchone()[0])

@staff_member_required
@require_POST
def archive(request,pk):
    if not request.user.is_superuser: return HttpResponse(status=403)
    with transaction.atomic():
        event=get_object_or_404(Event.objects.select_for_update(),pk=pk)
        if request.POST.get("mode") not in ("archive","open"):
            return HttpResponse("请选择归档或取消归档",status=400)
        close=request.POST["mode"]=="archive"
        if close and Attempt.objects.filter(round__event=event,status="收分中").exists():
            return HttpResponse("该场仍在收分，请先结束当前出场。",status=409)
        event.archived=close
        event.save(update_fields=["archived"])
    if not close and request.POST.get("source")=="setup":
        return redirect(f"/setup/event/{event.pk}/")
    return redirect("/?page=library")

@staff_member_required
@require_POST
def export_events(request):
    if not request.user.is_superuser: return HttpResponse(status=403)
    try:
        with transaction.atomic():
            events=Event.objects.select_for_update().order_by("pk")
            if request.POST.get("meet"):
                events=events.filter(meeting_id=request.POST["meet"])
            elif request.POST.get("scope")!="all":
                ids=request.POST.getlist("one") or request.POST.getlist("selected")
                if not ids or any(not i.isdecimal() for i in ids): raise ValueError("请勾选赛事")
                events=events.filter(pk__in=ids)
            events=list(events)
            if not events: raise ValueError("赛事为空")
            body=json.dumps({"format":FORMAT,"events":[snapshot(e) for e in events]},cls=DjangoJSONEncoder,ensure_ascii=False).encode()
            if len(body)>MAX_BYTES-4096: raise ValueError("所选数据超出单包上限，请分批导出或使用整机归档")
            blob=encrypted(body,request.POST.get("password"),True)
            Event.objects.filter(pk__in=[e.pk for e in events]).update(last_export=timezone.now())
    except (ValueError,DatabaseError) as exc:
        return HttpResponse(str(exc) if isinstance(exc,ValueError) else "导出失败，未更新备份记录",status=400)
    response=HttpResponse(blob,content_type="application/octet-stream")
    response["Content-Disposition"]='attachment; filename="aerial-events-'+timezone.localdate().isoformat()+'.aeb"'
    response["Cache-Control"]="no-store"
    return response

def restore_one(tables,meetings=None):
    if meetings is None:meetings={}
    tables.setdefault("certificatetemplate",[])
    tables.setdefault("meeting",[])
    for row in tables["meeting"]: row.setdefault("officials",None)
    for row in tables["meeting"]:
        row.setdefault("age_groups",None)
        row.setdefault("athletes",None)
    for row in tables.get("registration",[]): row.setdefault("pool_key","")
    for row in tables.get("roundofficial",[]): row.setdefault("role","")
    tables.setdefault("declarationchange",[])
    tables.setdefault("declaration",[])
    for row in tables["declaration"]: row.setdefault("right_ramp","")
    for row in tables.get("event",[]):
        for k,v in dict(meeting=None,kind="",format_name="",dd_overrides={},dd_revision=0).items():row.setdefault(k,v)
    for row in tables.get("attempt",[]):
        for k,v in dict(registration=None,suspended_for_switch=False,dd_manual=False,started_at=None,start_snapshot={},override_score=None,formula_score=None,legacy_media_event=None,right_ramp="").items():row.setdefault(k,v)
    for row in tables.setdefault("registration",[]): row.setdefault("removed",False)
    tables.setdefault("roundofficial",[])
    for row in tables.get("event",[]): row.setdefault("end_date",row["date"])
    for row in tables.get("event",[]): row.setdefault("report_directory","")
    for row in tables.get("advancement",[]): row.setdefault("units",None)
    for row in tables.get("round",[]):
        row.setdefault("result_overrides",{})
        row.setdefault("repechage","")
        row.setdefault("carry_score",False)
        row.setdefault("repeat_qualified",False)
    for row in tables.get("round",[]):
        for field,value in (("eligibility_required",False),("all_advance",False),("short_policy","actual"),("start_order","reverse")):row.setdefault(field,value)
    if set(tables)!={m._meta.model_name for m in SCOPE} or len(tables["event"])!=1:
        raise ValueError("档案缺表或包含多个主赛事")
    ids={m:{} for m in SCOPE}
    accounts={}
    for model in SCOPE:
        rows=tables[model._meta.model_name]
        for row in rows:
            if set(row)!={f.name for f in model._meta.fields}: raise ValueError("档案字段不匹配")
            key=row["id"]
            if type(key) is not int or key<=0 or key in ids[model]: raise ValueError("档案主键重复或无效")
            values={}
            timestamps={}
            for field in model._meta.fields:
                if field.primary_key: continue
                value=row[field.name]
                target=field.related_model
                if target is USER and value is not None:
                    if not isinstance(value,str) or not 0<len(value)<=150: raise ValueError("操作者标识无效")
                    if value not in accounts:
                        account=USER.objects.filter(username=value).first()
                        if not account:
                            account=USER(username=value,is_active=False);account.set_unusable_password();account.save()
                        accounts[value]=account.pk
                    value=accounts[value]
                elif target and value is not None:
                    value=ids[target][value]
                elif field.get_internal_type()=="BinaryField":
                    value=base64.b64decode(value,validate=True)
                    if model is PublishedFile and hashlib.sha256(value).hexdigest()!=row["sha256"]: raise ValueError("发布文件摘要不符")
                if getattr(field,"auto_now",False) or getattr(field,"auto_now_add",False): timestamps[field.attname]=value
                values[field.attname]=value
            if model is Meeting:
                values["live_round"]=None
                if key in meetings:
                    ids[Meeting][key]=meetings[key]
                    continue
            if model is Event:
                values["archived"]=False
            if model is Attempt:values["suspended_for_switch"]=False
            if model is Attempt and values["status"]=="收分中":
                values["status"]="成绩待定"
            if model is Bulletin:
                content=values["content"]
                for entry in content["rows"]: entry["id"]=ids[Attempt][entry["id"]]
                if content.get("published_id"):content["published_id"]=ids[Attempt][content["published_id"]]
            obj=model._base_manager.create(**values)
            ids[model][key]=obj.pk
            if model is Meeting: meetings[key]=obj.pk
            if timestamps: model._base_manager.filter(pk=obj.pk).update(**timestamps)
    Event.objects.filter(pk=next(iter(ids[Event].values()))).update(archived=True)

@staff_member_required
@require_POST
def import_events(request):
    if not request.user.is_superuser: return HttpResponse(status=403)
    file=request.FILES.get("backup")
    if not file or file.size>MAX_BYTES: return JsonResponse({"error":"请选择不超过 96 MiB 的赛事档案"},status=400)
    try:
        raw=file.read()
        digest=hashlib.sha256(raw).hexdigest()
        with transaction.atomic():
            data=json.loads(encrypted(raw,request.POST.get("password"),False))
            if data["format"]!=FORMAT or not isinstance(data["events"],list) or not data["events"]:raise ValueError
            events=data["events"]
            titles=[str(t["event"][0]["title"]) for t in events]
            binding=[request.user.pk,digest]
            if request.POST.get("op")!="restore":
                return JsonResponse({"events":titles,"token":signing.dumps(binding,salt=FORMAT)})
            if signing.loads(request.POST.get("token",""),salt=FORMAT,max_age=600)!=binding: raise ValueError
            meetings={}
            for tables in events: restore_one(tables,meetings)
        return JsonResponse({"restored":len(titles)})
    except (KeyError,IndexError,ValueError,TypeError,DatabaseError,signing.BadSignature):
        return JsonResponse({"error":"恢复未保存。请核对档案版本、密码、数据完整性，并重新预览。"},status=400)
