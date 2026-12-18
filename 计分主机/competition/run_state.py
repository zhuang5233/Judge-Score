from django.contrib.admin.views.decorators import staff_member_required
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST
from .models import Attempt, Meeting, Record, Round

CLOSED = ("已确认", "已公布", "DNS", "DNF", "DSQ", "退赛")


def current_attempt(r):
    active=Attempt.objects.filter(status="收分中").first()
    if active:
        return active if active.round_id==r.pk else None
    from django.db.models import Q
    selection=Record.objects.filter(
        Q(note__startswith="activate ·")|Q(note__startswith="重跳 ·")|
        Q(note__startswith="reopen ·")|Q(note__startswith="confirm ·")|
        Q(note__startswith="比赛阶段 ·")|Q(note__startswith="finish ·")).order_by("-pk").first()
    if not selection or selection.note.startswith("finish ·"):
        return None
    return Attempt.objects.filter(pk=selection.attempt_id,round=r,status__in=CLOSED).exclude(status="已公布").first()


def publish_current(a, operator):
    from .models import Scorecard, SeatReview
    from .views import recalculate
    from .reports import freeze
    if a.status=="已公布":
        return
    if a.status=="收分中":
        if SeatReview.objects.filter(attempt=a,closed_by__isnull=True).exists():
            raise ValueError("尚有分卡待管理员核查")
        cards=list(Scorecard.objects.filter(attempt=a).order_by("seat").values_list("values",flat=True))
        if len(cards)!=a.round.seats:
            raise ValueError("分卡未收齐，不能切换下一位或结束本轮")
        recalculate(a,cards)
        a.status="已确认"
    if a.status not in CLOSED:
        raise ValueError("请先处理当前选手的跳分或异常状态")
    a.outcome=a.status
    a.status="已公布"
    a.revision+=1
    a.save()
    freeze(a,operator)
    Record.objects.create(attempt=a,operator=operator,note="publish · 管理员切换出场或结束本轮")


def finish_if_complete(r):
    attempts = Attempt.objects.filter(round=r)
    complete = attempts.exists() and not attempts.exclude(status__in=CLOSED).exists()
    if r.phase == "开始" and complete:
        r.phase = "完赛"
        r.save(update_fields=["phase"])
    elif r.phase == "完赛" and not complete:
        r.phase = "准备"
        r.save(update_fields=["phase"])


@staff_member_required
@require_POST
@transaction.atomic
def control(request, pk):
    if not request.user.is_superuser:
        return HttpResponse(status=403)
    # Use the same lock order as scoring and field switching.
    list(Meeting.objects.select_for_update().order_by("pk"))
    r = get_object_or_404(Round.objects.select_for_update(), pk=pk)
    op = request.POST.get("op")
    if op not in ("prepare", "start"):
        return HttpResponse("比赛阶段无效", status=400)
    if r.event.archived:
        return HttpResponse("请先在赛事库启用比赛", status=409)
    attempts = Attempt.objects.filter(round=r).order_by("jump", "sequence")
    if op == "start":
        from .teams import check_round
        try:
            check_round(r, lock=True)
        except ValueError as exc:
            return HttpResponse(str(exc), status=409)
        if not attempts.exclude(status__in=CLOSED).exists():
            return HttpResponse("本轮没有待赛选手，请先编排出场或恢复需重评的选手", status=409)
    old = Attempt.objects.select_for_update().filter(status="收分中").exclude(round=r).first()
    if old:
        old.status = "成绩待定"
        old.suspended_for_switch = True
        old.revision += 1
        old.save(update_fields=["status", "suspended_for_switch", "revision"])
        Round.objects.filter(pk=old.round_id).update(phase="准备", paused=False)
        Record.objects.create(attempt=old, operator=request.user, note="比赛阶段 · 切换现场，保留已收分卡")
    if r.event.meeting_id:
        Meeting.objects.exclude(pk=r.event.meeting_id).update(live_round=None)
        Meeting.objects.filter(pk=r.event.meeting_id).update(live_round=r.pk)
    r.phase = "开始" if op == "start" else ("完赛" if r.phase == "完赛" else "准备")
    r.paused = False
    r.save(update_fields=["phase", "paused"])
    subject = attempts.filter(status="收分中").first()
    if not subject:
        subject = attempts.filter(status__in=CLOSED).exclude(status="已公布").first()
    if op == "start" and not subject:
        subject = attempts.filter(suspended_for_switch=True).first() or attempts.exclude(status__in=CLOSED).first()
        subject.status = "收分中"
        subject.suspended_for_switch = False
        subject.revision += 1
        subject.save(update_fields=["status", "suspended_for_switch", "revision"])
    subject = subject or attempts.first()
    if subject:
        Record.objects.create(attempt=subject, operator=request.user, note="比赛阶段 · " + r.phase)
    return redirect(f"/?round={r.pk}")
