import json
from django.core.serializers.json import DjangoJSONEncoder
from django.db import migrations


def migrate_events(apps,schema_editor):
    get=lambda name:apps.get_model("competition",name)
    Event,Meeting,Round,Attempt,Registration,Declaration,Official,Measure,Roster,Panel,Rule,Card=map(get,(
        "Event","Meeting","Round","Attempt","Registration","Declaration","Official","VenueMeasure","TeamRoster","RoundOfficial","RuleEdition","Scorecard"))
    labels={"AE":"个人","AES":"双人同步","AET":"混合团体"}
    def plain(value):return json.loads(json.dumps(value,cls=DjangoJSONEncoder))
    for original in list(Event.objects.filter(meeting__isnull=True)):
        rounds=list(Round.objects.filter(event=original).order_by("pk"))
        active=Attempt.objects.filter(round__event=original,status="收分中").first()
        kinds=list(dict.fromkeys(([next(r.discipline for r in rounds if r.pk==active.round_id)] if active else [])+
                                 [r.discipline for r in rounds]+list(Registration.objects.filter(event=original).values_list("discipline",flat=True))+list(Roster.objects.filter(event=original).values_list("discipline",flat=True)))) or ["AE"]
        details=plain({k:getattr(original,k) for k in ("venue","date","end_date","city","season","organizer","coorganizer")})
        details["end_date"]=details["end_date"] or details["date"]
        course=plain(list(Measure.objects.filter(event=original).values("section","length","height","slope")))
        meet=Meeting.objects.create(title=original.title,details=details,course=course,live_round=active.round_id if active else None)
        subjects=list(Official.objects.filter(event=original).values("id","name","unit","position","category"))
        editions=list(Rule.objects.filter(event=original).order_by("version"))
        title=original.title
        for idx,kind in enumerate(kinds):
            child=original
            if idx:
                child=Event.objects.get(pk=original.pk)
                child.pk=None
            child.meeting_id=meet.pk
            child.kind=kind
            child.format_name="custom"
            child.title=(title+" · "+labels.get(kind,kind))[:160] if len(kinds)>1 else title
            child.save()
            if idx:
                Round.objects.filter(event=original,discipline=kind).update(event=child)
                Registration.objects.filter(event=original,discipline=kind).update(event=child)
                Roster.objects.filter(event=original,discipline=kind).update(event=child)
                for data in subjects:
                    new=Official.objects.create(event=child,**{k:v for k,v in data.items() if k!="id"})
                    Panel.objects.filter(round__event=child,official_id=data["id"]).update(official=new)
                for data in course:Measure.objects.create(event=child,**data)
                for old in editions:
                    selected=[v for v in old.rules if v.get("discipline")==kind]
                    if selected:Rule.objects.create(event=child,version=old.version,editor_id=old.editor_id,reason=old.reason,rules=selected)
            for a in Attempt.objects.filter(round__event=child,round__discipline=kind).select_related("round").order_by("pk"):
                scope=Registration.objects.filter(event=child,discipline=kind,group=a.round.group)
                row=scope.filter(bib=a.bib).first()
                if not row:
                    code=f"legacy-{a.pk}"
                    while scope.filter(code=code).exists():code="L"+code
                    row=Registration.objects.create(event=child,discipline=kind,group=a.round.group,code=code,bib=a.bib,
                        name=a.name,unit=a.unit,status="已确认",sex={"M":"男","F":"女"}.get(a.dd_category,""))
                a.registration_id=row.pk
                a.legacy_media_event=original.pk
                # Old local DD values carry no reliable provenance. Preserve the effective value.
                a.dd_manual=a.round.dd_table=="local"
                if a.status not in ("就绪","DNS") and (a.status!="收分中" or Card.objects.filter(attempt=a).exists()):
                    a.start_snapshot=dict(legacy=True,code=a.code,dd=str(a.dd),ramp=a.ramp,manual=a.dd_manual)
                a.save(update_fields=["registration","legacy_media_event","dd_manual","start_snapshot"])
                if a.status!="重跳作废" and a.dd:
                    Declaration.objects.update_or_create(round_id=a.round_id,registration=row,jump=a.jump,
                        defaults=dict(code=a.code,dd=a.dd,ramp=a.ramp,dd_category=a.dd_category,dd_manual=a.dd_manual))


class Migration(migrations.Migration):
    dependencies=[("competition","0028_legacy_replay_location")]
    operations=[migrations.RunPython(migrate_events)]
