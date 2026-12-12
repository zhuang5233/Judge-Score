from hashlib import sha256
import json
from django import forms
from django.contrib.admin.views.decorators import staff_member_required
from django.db import transaction
from django.forms import inlineformset_factory
from django.http import HttpResponseForbidden,HttpResponse
from django.shortcuts import get_object_or_404,render,redirect
from .rule_editions import current,proposed,impact,consent_key,save_edition,RULE_FIELDS
from .admin import RoundRulesFormSet
from .models import Event,Round,Official,VenueMeasure,Attempt,EventDraft,RoundOfficial

class EventForm(forms.ModelForm):
    class Meta:
        model=Event
        fields=["title","season","organizer","coorganizer","city","venue","date","end_date"]
        widgets={name:forms.DateInput(attrs={"type":"date"},format="%Y-%m-%d") for name in ("date","end_date")}

    def clean(self):
        data=super().clean()
        if not data.get("end_date"):
            self.add_error("end_date","请选择结束日期，单日比赛请选同一天。")
        elif data.get("date") and data["end_date"]<data["date"]:
            self.add_error("end_date","结束日期须在开始日期当天或以后。")
        return data

class RoundForm(forms.ModelForm):
    @property
    def conditions(self):
        return [self[key] for key in ("start_time","end_time","weather","air_temperature",
            "snow_temperature","wind_speed","wind_direction","measured_at")]

    @property
    def rule_options(self):
        displayed={field.name for field in self.conditions} | {"quota","next_phase","repechage"}
        return [field for field in self.visible_fields() if field.name not in displayed]

    panel=forms.CharField(required=False,widget=forms.HiddenInput)
    class Meta:
        model=Round
        exclude=["event"]
        widgets={name:forms.DateTimeInput(attrs={"type":"datetime-local"},format="%Y-%m-%dT%H:%M") for name in ("start_time","end_time","measured_at")}
        labels={"start_time":"竞赛开始时间","end_time":"竞赛结束时间"}

Rules=inlineformset_factory(Event,Round,form=RoundForm,formset=RoundRulesFormSet,extra=0,
    min_num=1,validate_min=True,can_delete=True)
Officials=inlineformset_factory(Event,Official,exclude=["event"],extra=0,can_delete=True)
Measures=inlineformset_factory(Event,VenueMeasure,exclude=["event"],extra=0,can_delete=True)

def version(event):
    if not event.pk: return ""
    values=[list(Event.objects.filter(pk=event.pk).values())]
    for model in (Round,Official,VenueMeasure):
        values.append(list(model.objects.filter(event=event).order_by("pk").values()))
    values.append(list(RoundOfficial.objects.filter(round__event=event).order_by("round_id","official_id").values_list("round_id","official_id")))
    return sha256(json.dumps(values,default=str,sort_keys=True).encode()).hexdigest()

@staff_member_required
@transaction.atomic
def setup(request,pk=None,draft=None):
    if not request.user.is_superuser: return HttpResponseForbidden()
    event=get_object_or_404(Event.objects.select_for_update(),pk=pk) if pk else Event()

    saved=get_object_or_404(EventDraft.objects.select_for_update(),pk=draft) if draft else None
    data=request.POST if request.method=="POST" else (saved.fields if saved else None)
    if saved and data is not None:
        data=data.copy()
        if "group_plan" not in data:
            seen=[]
            for key,value in data.items():
                if key.startswith("rules-") and key.endswith("-group") and value:
                    group=[data.get(key[:-5]+"discipline",""),value]
                    if group[0] and group not in seen:seen.append(group)
            data["group_plan"]=json.dumps(seen)
        for key in list(data):
            if key.startswith("rules-") and key.endswith("-name"):
                for field,default in (("start_order","reverse"),("short_policy","actual")): data.setdefault(key[:-4]+field,default)
    revision=version(event) if pk else str(saved.revision if saved else 0)
    if request.method=="POST" and revision!=request.POST.get("revision"):
        return HttpResponse("资料已更新，请重新打开核对。",status=409)
    if request.method=="POST" and not pk and request.POST.get("op")=="draft":
        fields={k:v for k,v in request.POST.items() if k not in ("csrfmiddlewaretoken","revision","op")}
        if saved is None: saved=EventDraft()
        saved.fields=fields
        saved.title=fields.get("title","").strip()[:160] or "未命名比赛"
        saved.revision+=1
        saved.save()
        return redirect(f"/setup/draft/{saved.pk}/")
    old=current(event)
    if data is None and not pk and request.GET.get("copy","").isdecimal():
        source=get_object_or_404(Event,pk=request.GET["copy"])
        rows=current(source)
        data={"group_plan":json.dumps(list(dict.fromkeys((r["discipline"],r["group"]) for r in rows))),"origin":source.title}
        for prefix in ("officials","measures","rules"):
            data[prefix+"-TOTAL_FORMS"]=str(len(rows) if prefix=="rules" else 0)
            data[prefix+"-INITIAL_FORMS"]="0"
        for i,row in enumerate(rows):
            for key,value in row.items():
                if value is not False: data[f"rules-{i}-{key}"]=value
    if data is not None and "end_date" not in data:
        data=data.copy()
        data["end_date"]=event.end_date if event.pk and event.end_date else data.get("date","")
    form=EventForm(data,instance=event,initial={"end_date":event.end_date or event.date})

    groups=[]
    for title,cls,prefix in (("项目、组别与轮次",Rules,"rules"),("仲裁、技术官员与评分裁判",Officials,"officials"),("场地区段与跳台",Measures,"measures")):
        if prefix=="measures" and event.meeting_id:continue
        groups.append((title,cls(data,instance=event,prefix=prefix)))
    fs=groups[0][1]
    official_forms=groups[1][1]
    official_index={f.instance.pk:str(i) for i,f in enumerate(official_forms.initial_forms)}
    if data is None:
        for rf in fs.initial_forms:
            rf.initial["panel"]=json.dumps([official_index[x] for x in rf.instance.roundofficial_set.values_list("official_id",flat=True)])
    if event.meeting_id:
        for name in form.fields:
            if name!="title": form.fields[name].disabled=True
        for rf in fs.forms:
            rf.fields["discipline"].initial=event.kind
    group_error=""
    changes=[]
    confirmation=""
    reason=(data or {}).get("rule_reason","").strip()
    source_title=(data or {}).get("origin","")[:160]
    existing=list(event.round_set.order_by("pk").values_list("discipline","group")) if pk else []
    if data is not None:
        try:
            declared=json.loads(data.get("group_plan","[]"))
            if not isinstance(declared,list) or len(declared)>500: raise ValueError
            if any(not isinstance(row,list) or len(row)!=2 or row[0] not in ("AE","AET","AES") or not isinstance(row[1],str) or not row[1].strip() or len(row[1])>100 for row in declared): raise ValueError
            existing=list(dict.fromkeys((d,g.strip()) for d,g in declared))
        except (TypeError,ValueError):
            group_error="项目与组别格式无效，请重新选择。"
    if request.method=="POST":
        valid=[form.is_valid()]+[fs.is_valid() for _,fs in groups]
        panels=[]
        if all(valid):
            from django.utils import timezone
            fs=groups[0][1]
            for rf in fs:
                row=rf.cleaned_data
                if not row or row.get("DELETE"): continue
                start=row.get("start_time")
                end=row.get("end_time")
                if any(v and not form.cleaned_data["date"]<=timezone.localtime(v).date()<=form.cleaned_data["end_date"] for v in (start,end)):
                    rf.add_error("start_time","竞赛时间须在赛事起止日期内。")
                    valid.append(False)
                if start and end and end<start:
                    rf.add_error("end_time","结束时间早于开始时间。")
                    valid.append(False)
                try:
                    indices=json.loads(row.get("panel") or "[]")
                    if not isinstance(indices,list): raise ValueError
                    selected=[]
                    for key in indices:
                        if not isinstance(key,str) or not key.isdecimal(): raise ValueError
                        selected_form=official_forms.forms[int(key)]
                        if not selected_form.cleaned_data.get("name") or selected_form.cleaned_data.get("DELETE"): raise ValueError
                        selected.append(selected_form)
                    panels.append((rf,selected))
                except (IndexError,ValueError,TypeError):
                    rf.add_error("panel","本轮所选人员已变更，请重新选择。")
                    valid.append(False)

            configured={(f.cleaned_data["discipline"],f.cleaned_data["group"]) for f in fs.forms if f.cleaned_data and not f.cleaned_data.get("DELETE")}
            if event.kind and any(kind!=event.kind for kind,group in configured): group_error="项目与本场比赛类型不符"
            missing=set(existing)-configured
            extra=configured-set(existing)
            if missing: group_error="以下组别缺少规则："+"、".join(g for _,g in sorted(missing))
            elif extra: group_error="请在项目与组别中登记："+"、".join(g for _,g in sorted(extra))
        if pk and all(valid):
            expected_ids=set(event.round_set.values_list("pk",flat=True))
            received_ids=[rf.instance.pk for rf in fs.initial_forms]
            if len(received_ids)!=len(expected_ids) or set(received_ids)!=expected_ids:
                group_error="轮次清单已变化，请重新打开核对。"
        if all(valid) and not group_error:
            new=proposed(groups[0][1])
            if pk and old and new!=old:
                changes=impact(event,old,new)
                confirmation=consent_key(event,revision,new,reason)
                if len(reason)>300:
                    group_error="规则修订备注最多 300 字。"
                elif not event.meeting_id and request.POST.get("accept")!=confirmation:
                    group_error="请核对变更清单，然后确认本次版本。"
        if all(valid) and not group_error:
            event=form.save()
            for _,fs in groups:
                fs.instance=event
                fs.save()
            for rf,selected in panels:
                ids={f.instance.pk for f in selected}
                links=rf.instance.roundofficial_set
                links.exclude(official_id__in=ids).delete()
                for official_id in ids:
                    links.get_or_create(official_id=official_id)
            save_edition(event,old,current(event),request.user,reason or ("管理员修订规则" if pk else "复制规则："+source_title if source_title else "建赛时锁定"))
            if saved: saved.delete()
            first=event.round_set.order_by("pk").first()
            return redirect(f"/?page=rules&round={first.pk}")
        if not pk and saved is None:
            fields={k:v for k,v in request.POST.items() if k not in ("csrfmiddlewaretoken","revision","op")}
            saved=EventDraft.objects.create(title=fields.get("title","").strip()[:160] or "未命名比赛",fields=fields)
            revision=str(saved.revision)
    from .workspace import NAV
    return render(request,"competition/setup.html",dict(nav=NAV,selection=event.round_set.first() if pk else None,page="rules" if pk else "library",form=form,groups=groups,event=event,
        changes=changes,confirmation=confirmation,rule_reason=reason,origin=source_title,plan=list(dict.fromkeys(existing)),group_error=group_error,revision=revision,saved=saved,wizard_step=(data or {}).get("wizard_step",0),bound=request.method=="POST"))
