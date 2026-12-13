"""Print access follows the secretary's active device binding."""
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .models import Device, Event, Round

SECRETARY = "竞赛秘书"


def secretary_device(user):
    if not (user.is_authenticated and user.is_active and user.is_staff):
        return None
    return Device.objects.select_related("event").filter(
        account=user, position=SECRETARY, paired=True, event__archived=False,
    ).first()


def print_events(user):
    events = Event.objects.all()
    if user.is_active and user.is_staff and user.is_superuser:
        return events
    device = secretary_device(user)
    if device is None:
        raise PermissionDenied
    if device.event.meeting_id:
        return events.filter(meeting_id=device.event.meeting_id, archived=False)
    return events.filter(pk=device.event_id, archived=False)


@never_cache
@require_GET
def station(request):
    from .workspace import PRINT_NAV, workspace_context

    page = request.GET.get("page", "reports")
    if page not in {key for key, _, _ in PRINT_NAV}:
        raise Http404
    rounds = Round.objects.filter(event__in=print_events(request.user)).select_related("event").order_by("pk")
    round_id = request.GET.get("round")
    if round_id and (not round_id.isascii() or not round_id.isdecimal() or len(round_id)>18):
        raise Http404
    selection = get_object_or_404(rounds, pk=round_id) if round_id else rounds.first()
    if not selection:
        return HttpResponse("本赛事尚无可打印的比赛轮次")
    context = workspace_context(request, page, selection, (), None)
    choices = {}
    for stage in rounds:
        choices.setdefault(stage.event_id, stage)
    context.update(selection=selection, print_station=True, print_choices=choices.values(),
                   nav=[("打印", PRINT_NAV)], job=SECRETARY)
    return render(request, "competition/desk.html", context)
