from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction,connection
import json
from .models import Attempt,Bulletin,Event,Round
from .run_state import current_attempt
from public_results.protocol import IDENTITY,ROW,RANK,validate


def fields(row,names):
    return {key:row[key] for key in names}


def identity(a):
    return {key:str(getattr(a,key)) if key=="dd" and a.dd is not None else getattr(a,key) for key in IDENTITY}


def snapshot(feed):
    nested=connection.in_atomic_block
    with transaction.atomic():
        if not nested and connection.vendor=="postgresql":
            with connection.cursor() as cursor:cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        return build_snapshot(feed)


def build_snapshot(feed):
    # A read-only repeatable snapshot observes publication and selection atomically.
    if feed.meeting_id:
        from .models import Meeting
        meeting=Meeting.objects.get(pk=feed.meeting_id)
        events=Event.objects.filter(meeting=meeting).order_by("pk")
        title=meeting.title
        live=meeting.live_round
    else:
        event=Event.objects.get(pk=feed.event_id)
        events=Event.objects.filter(pk=event.pk)
        title=event.title
        active=Attempt.objects.filter(round__event=event,status="收分中").first()
        live=active.round_id if active else None
    events=list(events)
    if not events:raise ValueError("赛事已无可发布的独立比赛")
    source=events[0]
    stages=[]
    rounds=list(Round.objects.filter(event__in=events).select_related("event").order_by("pk"))
    if live is not None and live not in {r.pk for r in rounds}:raise ValueError("赛事当前轮次不在本赛事内")
    for r in rounds:
        latest=Bulletin.objects.filter(round=r).order_by("-version").first()
        rows=[fields(row,ROW) for row in latest.content["rows"]] if latest else []
        units={}
        for row in rows:
            key=row["team"] if r.discipline=="AET" else row["bib"]
            if row["unit"] not in units.setdefault(key,[]):units[key].append(row["unit"])
        ranks=[]
        if latest:
            from .ranking import ranking,previous_scores
            source_ranks=latest.content["standings"] if "standings" in latest.content else ranking(latest.content["rows"],r,previous_scores(r))
            ranks=[fields(dict(row,unit=" ／ ".join(units[row["bib"]])),RANK) for row in source_ranks]
        current=None
        if r.pk==live:
            a=current_attempt(r)
            if a is None and r.phase=="准备":a=Attempt.objects.filter(round=r,status__in=("就绪","成绩待定")).order_by("jump","sequence").first()
            if a is not None:current=identity(a)
        done={row["id"] for row in rows}
        upcoming=[identity(a) for a in Attempt.objects.filter(round=r).exclude(pk__in=done).order_by("jump","sequence")]
        stages.append(dict(id=str(r.pk),event=r.event.title,group=r.group,name=r.name,discipline=r.discipline,
                           phase=r.phase,paused=r.paused,current=current,upcoming=upcoming,rows=rows,standings=ranks,
                           version=latest.version if latest else 0,published_at=latest.created.isoformat() if latest else None,
                           published_id=latest.content["published_id"] if latest else None))
    value=dict(schema=1,title=title,venue=source.venue,date=source.date_range,publishing=feed.enabled,
               live_round=str(live) if live is not None else None,rounds=stages)
    return validate(json.loads(json.dumps(value,cls=DjangoJSONEncoder)))
