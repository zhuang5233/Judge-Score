from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q,F
from django.http import HttpResponse
from django.shortcuts import get_object_or_404,redirect,render
from django.views.decorators.http import require_http_methods
from .models import (Meeting,Event,Round,Attempt,Scorecard,Record,SeatReview,Advancement,PublishedFile,Bulletin,
                     ReportBook,StartList,Registration,RuleEdition,TeamRoster,Device,TeamDeclarationAccess)
from .workspace import NAV


@staff_member_required
@require_http_methods(['GET','POST'])
@transaction.atomic
def remove(request,pk,whole=False):
    if not request.user.is_superuser:return HttpResponse(status=403)
    target=get_object_or_404(Meeting.objects.select_for_update() if whole else Event.objects.select_for_update(),pk=pk)
    events=list(Event.objects.select_for_update().filter(meeting=target).order_by('pk')) if whole else [target]
    ids=[e.pk for e in events]
    rounds=list(Round.objects.select_for_update().filter(event_id__in=ids).order_by('pk'))
    attempts=Attempt.all_attempts.filter(round__event_id__in=ids)
    if request.method=='POST':
        if request.POST.get('confirm')!='delete':return HttpResponse('请先核对删除范围',status=400)
        if attempts.filter(status='收分中',round__paused=False).exists():return HttpResponse('比赛仍在收分，请先暂停再删除',status=409)
        external=Advancement.objects.filter(Q(source__event_id__in=ids)|Q(target__event_id__in=ids)).exclude(source__event_id__in=ids,target__event_id__in=ids)
        if external.exists() or Attempt.all_attempts.exclude(round__event_id__in=ids).filter(replaces__in=attempts).exists():
            return HttpResponse('该场与其他比赛有数据关联，请先解除关联',status=409)
        Event.objects.filter(pk__in=ids).update(archived=False)
        devices=Device.objects.filter(event_id__in=ids)
        accounts=list(devices.values_list('account_id',flat=True))+list(TeamDeclarationAccess.objects.filter(event_id__in=ids).values_list('operator_id',flat=True))
        get_user_model().objects.filter(pk__in=accounts,is_superuser=False).update(is_active=False)
        devices.delete()
        Advancement.objects.filter(source__event_id__in=ids).delete()
        PublishedFile.objects.filter(bulletin__round__event_id__in=ids).delete()
        for model in (Record,Scorecard,SeatReview):model.objects.filter(attempt__in=attempts).delete()
        attempts.update(replaces=None)
        attempts.delete()
        Bulletin.objects.filter(round__event_id__in=ids).delete()
        StartList.objects.filter(round__event_id__in=ids).delete()
        Registration.objects.filter(event_id__in=ids).delete()
        ReportBook.objects.filter(event_id__in=ids).delete()
        RuleEdition.objects.filter(event_id__in=ids).delete()
        TeamRoster.objects.filter(event_id__in=ids).delete()
        Meeting.objects.filter(live_round__in=[r.pk for r in rounds]).update(live_round=None)
        Round.objects.filter(event_id__in=ids).delete()
        Event.objects.filter(pk__in=ids).delete()
        if whole:target.delete()
        elif target.meeting_id:Meeting.objects.filter(pk=target.meeting_id).update(revision=F("revision")+1)
        return redirect('/?page=library')
    counts=[('比赛',len(events)),('轮次',len(rounds)),('运动员',Registration.objects.filter(event_id__in=ids).count()),('出场记录',attempts.count()),('分卡',Scorecard.objects.filter(attempt__in=attempts).count()),('正式成绩册',ReportBook.objects.filter(event_id__in=ids).count())]
    return render(request,'competition/delete.html',dict(target=target,whole=whole,events=events,counts=counts,nav=NAV,page='library'))
