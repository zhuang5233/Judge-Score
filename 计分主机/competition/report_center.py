from collections import defaultdict
from copy import copy
from decimal import Decimal, ROUND_DOWN
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from math import ceil
import json
import re

from django.contrib.admin.views.decorators import staff_member_required
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.http import content_disposition_header
from django.views.decorators.clickjacking import xframe_options_sameorigin

from .models import Advancement, Attempt, Bulletin, ReportBook, Round
from .reports import detail_groups, sync_details
from .printing import print_events

KINDS={'start':'出发顺序','results':'分轮成绩','overall':'总成绩','confirm':'运动员确认单','bib':'BIB 号码布分配单'}
REPORT_PAGES={
    'reports':('成绩公告',('overall','results')),
    'start-orders':('出发顺序',('start',)),
    'athlete-confirmation':('运动员确认单',('confirm',)),
    'bib-assignment':('BIB 号码布分配单',('bib',)),
}


def number(value, places=1):
    if value is None or value=='':return ''
    return format(Decimal(str(value)).quantize(Decimal(1).scaleb(-places),rounding=ROUND_DOWN),f'.{places}f')


def tie_values(standings):
    groups=defaultdict(list)
    for row in standings:
        if row['score'] is not None and row['score']!='':groups[Decimal(row['score'])].append(row)
    values={}
    for rows in groups.values():
        if len(rows)<2:continue
        for index,parts in enumerate(zip(*(row['tie'] for row in rows))):
            if len({Decimal(str(value)) for value in parts})<2:continue
            for row,value in zip(rows,parts):
                value=Decimal(str(value)).copy_abs()
                values[row['bib']]=number(value,max(1,-value.as_tuple().exponent))
            break
    return values


def difficulty(value):
    text=number(value,4)
    return text[:-1] if text and text.endswith('0') else text


def catalog(selection):
    rows=[]
    rounds=list(selection.event.round_set.filter(discipline=selection.discipline).order_by('group','pk'))
    for group in dict.fromkeys(r.group for r in rounds):
        stages=[r for r in rounds if r.group==group]
        terminal=next((r for r in reversed(stages) if not r.quota and not r.all_advance),None)
        if terminal:
            b=terminal.bulletin_set.order_by('-version').first()
            rows.append(dict(key=f'overall:{terminal.pk}',kind='overall',label=group+' · 总成绩',round=terminal,available=bool(b and b.content.get('overall')),reason='本组尚未形成总成绩'))
        ordered=sorted(stages,key=lambda r:('预' in r.name or 'qual' in r.name.lower(),r.pk))
        for r in ordered:
            b=r.bulletin_set.order_by('-version').first()
            rows.append(dict(key=f'results:{r.pk}',kind='results',label=group+' · '+r.name,round=r,available=bool(b),reason='尚无已公布成绩'))
        for r in stages:
            rows.append(dict(key=f'start:{r.pk}',kind='start',label=group+' · '+r.name,round=r,available=start_attempts(r).exists(),reason='本轮尚未编排出场'))
    for index,item in enumerate(rows,1):item['order']=index
    return rows


def start_attempts(r):
    return Attempt.objects.filter(round=r).exclude(status='取消编排').order_by('jump','sequence')


def cumulative_predecessors(r):
    """Follow only carry-forward rounds where the previous field all qualified."""
    seen={r.pk}
    while r.carry_score:
        source=Round.objects.filter(event_id=r.event_id,discipline=r.discipline,group=r.group,
                                    next_phase=r.name,all_advance=True).first()
        if source is None or source.pk in seen: break
        seen.add(source.pk)
        yield source
        r=source


def round_label(stage,jump):
    return f"{stage.name}第{jump}轮" if stage.jumps>1 else stage.name


def numbered_round(number):
    digits='零一二三四五六七八九'
    tens,ones=divmod(number,10)
    if number<10:
        label=digits[ones]
    elif number<100:
        label=(digits[tens] if tens>1 else '')+'十'+(digits[ones] if ones else '')
    else:
        label=str(number)
    return f'第{label}轮'


def start_table(r):
    current=list(start_attempts(r))
    lineups=[(stage,list(start_attempts(stage))) for stage in reversed(list(cumulative_predecessors(r)))] if current else []
    lineups.append((r,current))
    rows=[]
    groups={}
    registered={a.bib:a.registration_id for _,lineup in lineups for a in lineup if a.registration_id}
    for stage,lineup in lineups:
        for a in lineup:
            row=dict(jump=a.jump,sequence=a.sequence,bib=a.bib,name=a.name,unit=a.unit,team=a.team,code=a.code,
                     ramp=' / '.join(filter(None,(a.ramp,a.right_ramp))),
                     dd_text=difficulty(a.dd) if a.dd is not None else '待申报',round_label=round_label(stage,a.jump))
            rows.append(row)
            registration=a.registration_id or registered.get(a.bib)
            key=('registered',registration) if registration else ('bib',a.bib)
            groups.setdefault(key,dict(identity=row,rounds=[]))['rounds'].append(row)
    return dict(starts=rows,start_athletes=list(groups.values()),
                multi_round=len(lineups)>1 or r.jumps>1)


def previous_report_bulletins(r):
    """Use the exact source editions that supplied the published cumulative score."""
    sources=[]
    for source in cumulative_predecessors(r):
        link=Advancement.objects.filter(source=source,target=r).select_related('bulletin').first()
        if link is None: break
        sources.append((source,link.bulletin))
        r=source
    return list(reversed(sources))


def group_result_rounds(jumps):
    people={}
    for row in jumps:
        person=people.setdefault(row['bib'],dict(identity=row,rounds=[],rowspan=0))
        person['rounds'].append(row)
        person['rowspan']+=len(row['lines'])+2
    return list(people.values())


def roster_rows(r):
    from .registration import entries, roster_for_edit, team_units
    registry=entries(r).exclude(status='退赛')
    members=roster_for_edit(r).members if r.discipline!='AE' else []
    if members:
        registry=registry.exclude(code__in=team_units(members,r))
    rows=[dict(name=m['name'],unit=m['unit'],sex=m['gender'],bib=m['bib'],
               position=f"{m['team']} / {m['slot']}") for m in members]
    rows.extend(dict(name=row.name,unit=row.unit,sex=row.sex,bib=row.bib,position='') for row in registry)
    def bib_key(row):
        return tuple((0,int(part)) if part.isdecimal() else (1,part.casefold())
                     for part in re.split(r'(\d+)',row['bib']))
    return sorted(rows,key=lambda row:(row['unit'],not row['bib'],bib_key(row),row['name']))


def roster_catalog(selection,kind):
    stages=list(selection.event.round_set.filter(discipline=selection.discipline).order_by('group','pk'))
    groups={stage.group:stage for stage in reversed(stages)}
    return [dict(key=f'{kind}:{stage.pk}',kind=kind,label=group,round=stage,
                 available=bool(roster_rows(stage)),reason='本组尚无运动员',order=index)
            for index,(group,stage) in enumerate(sorted(groups.items()),1)]


def metadata(r):
    officials=list((r.event.official_set.filter(roundofficial__round=r) if r.roundofficial_set.exists() else r.event.official_set.all()).values('category','position','name','unit'))
    officials.sort(key=lambda x:({'仲裁委员会':0,'赛事官员':1,'评分裁判':2}[x['category']],x['position']))
    return dict(officials=officials,course=list(r.event.venuemeasure_set.values('section','length','height','slope')),weather=r.weather,air=r.air_temperature,snow=r.snow_temperature,wind=r.wind_speed,wind_direction=r.wind_direction)


def identity(row, attempts):
    person=attempts[row['id']].registration if row.get('id') in attempts else None
    return dict(bib=row['bib'],name=row['name'],unit=row['unit'],year=person.birth_year if person else None)


def group_identity(rows,attempts,data):
    person=identity(rows[0],attempts)
    if data['discipline']=='AET':
        person['bib']=rows[0]['team']
        owners={m['owner'] for m in data.get('members',[]) if m['team']==rows[0]['team']}
        if len(owners)>1 or '' in owners:raise ValueError('混团报队单位缺失或不一致')
        if owners:person['unit']=next(iter(owners))
    return person


def jump(row, data):
    result=dict(row,dd_text=difficulty(row['dd']),score=number(row['score'],2),lines=[],total='',exception=row['outcome'] if row['outcome'] not in ('','已确认') else '')
    if data['discipline'] in ('AE','AET'):
        detailed=detail_groups({**data,'rows':[row]})
        if detailed:
            for label,values,effective in detailed[0][1][:3]:
                result['lines'].append(dict(label={'Landing':'LDG'}.get(label,label),cells=[dict(value=number(v),dropped=d) for v,d in values],effective=number(effective)))
            result['total']=number(detailed[0][1][-1][2])
    else:
        detailed=sync_details({**data,'rows':[row]})
        if detailed:
            _,cards,base=detailed[0]
            action=data['panel']['seats']-3
            fields=['Air','Form','LDG','起跳','旋转','着陆','落区','滑出']
            for index,label in enumerate(fields):
                cells=[]
                for card in cards:
                    applicable=(index<3 and card['seat']<=action) or (index>=3 and card['seat']>action)
                    cells.append(dict(value=number(card['parts'][index if index<3 else index-3][1]) if applicable else '',dropped=card.get('discarded',False)))
                result['lines'].append(dict(label=label,cells=cells,effective=''))
            result['total']=number(base,3)
            result['action']=number(sum(c['total'] for c in cards if c['seat']<=action and not c.get('discarded'))/(2 if action==4 and data['panel']['method']=='half' else 1))
            result['synchronization']=number(sum(c['total'] for c in cards if c['seat']>action))
    return result


def effective_rows(rows,r):
    if r.aggregation=='sum':return rows
    from .ranking import ranking
    rule=copy(r);rule.aggregation='best';rule.carry_score=False;rule.result_overrides={}
    jumps=defaultdict(list)
    for row in rows:jumps[row['jump']].append(row)
    def measure(group):
        ranked=ranking(group,rule)[0]
        return (ranked['score'] is not None,ranked['score'] if ranked['score'] is not None else Decimal('-1'),ranked['tie'])
    return max(jumps.values(),key=measure)


def document(r,kind):
    if kind not in KINDS:raise ValueError('报表类型无效')
    event=r.event
    stamp=timezone.localtime()
    event_title=event.meeting.title if event.meeting_id else event.title
    venue=" · ".join(dict.fromkeys(x for x in (event.city,event.venue) if x))
    header_margin=112+23*ceil(len(event_title)/31)+12*max(0,ceil(len(venue)/54)-1)
    context=dict(kind=kind,title=KINDS[kind],event=event_title,venue=venue,header_margin=header_margin,date=event.date_range,group=r.group,phase=r.name,discipline=r.discipline,start_time=timezone.localtime(r.start_time).strftime('%H:%M') if r.start_time else '',created=stamp.strftime('%Y-%m-%d %H:%M'),groups=[],starts=[],complete=False,source={},**metadata(r))
    if kind in ('confirm','bib'):
        rows=roster_rows(r)
        if not rows: raise ValueError('本组尚无运动员')
        by_unit=defaultdict(list)
        for row in rows: by_unit[row['unit']].append(row)
        context.update(complete=True,phase='',start_time='',source=dict(type='roster',round=r.pk),
                       roster_groups=[dict(unit=unit,rows=people) for unit,people in by_unit.items()])
        return context
    if kind=='start':
        if not start_attempts(r).exists(): raise ValueError('本轮尚未编排出场')
        table=start_table(r)
        starts=table['starts']
        context.update(complete=True,source=dict(type='start',round=r.pk),**table,
                       count=len({row['team'] for row in starts}) if r.discipline=='AET' else len(table['start_athletes']),
                       units=len({row['unit'] for row in starts}))
        return context
    attempts={a.pk:a for a in Attempt.objects.filter(round=r).select_related('registration')}
    b=r.bulletin_set.order_by('-version').first()
    if not b:raise ValueError('本轮尚无已公布成绩')
    data=b.content
    context.update(source=dict(type='results',id=b.pk,version=b.version),seats=list(range(1,data.get('panel',{'seats':r.seats})['seats']+1)),complete=bool(data.get('complete')) and not Attempt.objects.filter(round=r).exclude(status='已公布').exists())
    if kind=='overall':
        if not data.get('overall'):raise ValueError('本组尚未形成总成绩')
        sources={r.name:b};pending=[r];visited={r.pk}
        while pending:
            target=pending.pop(0)
            for link in Advancement.objects.filter(target=target).select_related('source','bulletin'):
                if link.source_id not in visited:
                    sources[link.source.name]=link.bulletin;pending.append(link.source);visited.add(link.source_id)
        for phase in dict.fromkeys(row['phase'] for row in data['overall']):
            stage=sources[phase];stage_data=stage.content
            stage_attempts={a.pk:a for a in Attempt.objects.filter(round=stage.round).select_related('registration')}
            entries=[]
            ties=tie_values(stage_data['standings'])
            for ranked in (x for x in data['overall'] if x['phase']==phase):
                rows=[x for x in stage_data['rows'] if (x['team'] if r.discipline=='AET' else x['bib'])==ranked['bib']]
                if not rows:raise ValueError('总成绩缺少对应阶段的成绩明细')
                selected=effective_rows(rows,stage.round)
                chosen=[{**jump(x,stage_data),'year':identity(x,stage_attempts)['year']} for x in selected]
                person=group_identity(selected,stage_attempts,stage_data)
                normal=next((row for row in chosen if not row['exception']),None)
                if normal:normal['show_total']=True
                entries.append(dict(rank=ranked['rank'],identity=person,jumps=chosen,score=number(ranked['score'],2),exception=chosen[0]['exception'],tie=ties.get(ranked['bib'],'' )))
            context['groups'].append(dict(label=phase,entries=entries))
        context['source']['stages']=[[v.pk,v.version] for v in sources.values()]
    else:
        def key(row):
            return row['team'] if r.discipline=='AET' else row['bib']

        by_unit=defaultdict(list)
        for row in data['rows']: by_unit[key(row)].append(row)
        from .ranking import ranking,previous_scores
        standings=data['standings'] if 'standings' in data else ranking(data['rows'],r,previous_scores(r))
        qualification=Advancement.objects.filter(source=r,bulletin=b,target__name=r.next_phase).first() if r.next_phase else None
        qualified=set(qualification.units) if qualification else set()
        ties=tie_values(standings)
        history=previous_report_bulletins(r)
        multi_round=bool(history) or r.jumps>1
        result_phase=r.name
        round_labels={}
        if history:
            stages=[stage for stage,_ in history]+[r]
            names=[re.fullmatch(r'(预赛|决赛)第([1-9][0-9]*)轮',stage.name) for stage in stages if stage.jumps==1]
            if len(names)==len(stages) and all(names) and len({name[1] for name in names})==1:
                result_phase=names[0][1]
                round_labels={stage.pk:numbered_round(int(name[2])) for stage,name in zip(stages,names)}
        context.update(result_phase=result_phase,multi_round=multi_round,
                       total_label='总分（相加）' if r.aggregation=='sum' or history else '总分（取最佳）')
        grouped=defaultdict(list)
        prior=defaultdict(list)
        if history:
            context['source']['previous']=[[snapshot.pk,snapshot.version] for _,snapshot in history]
            nseats=max(len(context['seats']),*(snapshot.content.get('panel',{'seats':stage.seats})['seats'] for stage,snapshot in history))
            context['seats']=list(range(1,nseats+1))
            for stage,snapshot in history:
                earlier={a.pk:a for a in Attempt.objects.filter(round=stage).select_related('registration')}
                for row in snapshot.content['rows']:
                    prior[key(row)].append({**jump(row,snapshot.content),'year':identity(row,earlier)['year'],
                                            'round_label':round_labels.get(stage.pk,round_label(stage,row['jump']))})
        for ranked in standings:
            bib=ranked['bib']
            rows=by_unit[bib]
            group=('晋级'+r.next_phase if bib in qualified else '未晋级') if qualification else ''
            counted={row['id'] for row in effective_rows(rows,r)}
            current=[{**jump(row,data),'counted':row['id'] in counted,'year':identity(row,attempts)['year'],
                      'round_label':numbered_round(row['jump']) if r.jumps>1 else round_labels.get(r.pk,r.name)}
                     for row in rows]
            jumps=prior.pop(bib,[])+current
            score=number(ranked['score'],2)
            grouped[group].append(dict(rank=ranked['rank'],identity=group_identity(rows,attempts,data),
                jumps=jumps,people=group_result_rounds(jumps) if multi_round else [],
                show_round_score=r.discipline!='AET' and (multi_round or score!=current[0]['score']),
                score=score,tie=ties.get(bib,''),team=bib if r.discipline=='AET' else ''))
        if prior:
            for bib,jumps in prior.items():
                grouped['尚无本轮公布成绩'].append(dict(rank=None,identity=jumps[0],jumps=jumps,
                    people=group_result_rounds(jumps),score='',tie='',team=bib if r.discipline=='AET' else ''))
        if history:
            for entries in grouped.values():
                for entry in entries:
                    for detail in entry['jumps']:
                        for line in detail['lines']:
                            line['cells'].extend([dict(value='',dropped=False)]*(len(context['seats'])-len(line['cells'])))
        context['groups']=[dict(label=label,entries=entries) for label,entries in grouped.items()]
    entries=[row for group in context['groups'] for row in group['entries']]
    context['abbreviations']=[('DD','难度系数'),('J','裁判'),('LDG','着陆'),('Tie','破平值')]
    outcomes={row['outcome'] for group in context['groups'] for entry in group['entries'] for row in entry['jumps']}
    context['abbreviations'] += [(key,label) for key,label in [('DNS','未出发'),('DNF','未完成'),('DSQ','取消资格')] if key in outcomes]
    context['count']=len(entries)
    context['units']=len({row['identity']['unit'] for row in entries})
    return context


def render_document(context,fmt='pdf'):
    html=render_to_string('competition/report_document.html',context)
    if fmt=='html':return html
    from weasyprint import HTML
    return HTML(string=html).write_pdf()


def file_response(payload,name):
    response=HttpResponse(payload,content_type='application/pdf')
    response['Content-Disposition']=content_disposition_header(False,name+'.pdf')
    response['Cache-Control']='no-store, private'
    return response


def filename(event,contexts,version=None):
    title=str(event.date)+'_'+event.title
    scopes=list(dict.fromkeys((c['discipline'],c['group']) for c in contexts))
    title+='_'+({'AE':'个人','AET':'混团','AES':'双人'}[scopes[0][0]]+'_'+scopes[0][1] if len(scopes)==1 else '多组')
    title+='_'+'_'.join(filter(None,(contexts[0]['phase'],contexts[0]['title']))) if len(contexts)==1 else '_'+(contexts[0]['title'] if len({c['kind'] for c in contexts})==1 else '成绩册')
    title=re.sub(r'[\\/:*?"<>|\x00-\x1f]','_',title)
    while len(title.encode('utf-8'))>205:title=title[:-1]
    return title+(f'_v{version}' if version else '')+f'_E{event.pk}'


@staff_member_required
@xframe_options_sameorigin
def output(request,pk):
    events=print_events(request.user)
    if request.method not in ('GET','POST'):return HttpResponse(status=405)
    query=request.POST if request.method=='POST' else request.GET
    keys=query.getlist('doc')
    if not keys:return HttpResponse('请勾选需要输出的表单',status=400)
    if len(set(keys))!=len(keys):return HttpResponse('表单不能重复选择',status=400)
    publish=request.method=='POST' and query.get('op')=='publish'
    try:
        with transaction.atomic():
            event=get_object_or_404(events.select_for_update() if publish else events,pk=pk)
            contexts=[];ordered=[]
            for index,key in enumerate(keys):
                match=re.fullmatch(r'(start|results|overall|confirm|bib):([1-9][0-9]*)',key)
                if not match:raise ValueError('表单标识无效')
                order=int(query.get('order_'+key,str(index+1)))
                ordered.append((order,index,match.groups()))
            for _,_,(kind,round_id) in sorted(ordered):
                r=get_object_or_404(Round.objects.select_related('event'),pk=round_id,event=event)
                context=document(r,kind)
                if publish and not context['complete']:return HttpResponse(r.group+' '+r.name+' 尚未全部公布，只能预览或打印进行中成绩',status=409)
                contexts.append(context)
            # Rendering time is shown in the footer, but excluded from the document identity.
            canonical=[{k:v for k,v in c.items() if k!='created'} for c in contexts]
            markup=''.join(render_document({**c,'created':''},fmt='html') for c in contexts)
            digest=sha256((json.dumps(canonical,default=str,sort_keys=True,ensure_ascii=False)+markup).encode()).hexdigest()
            old=ReportBook.objects.filter(event=event,manifest__fingerprint=digest).order_by('-version').first() if publish else None
            if old:
                book=old;payload=bytes(old.payload)
            else:
                from pypdf import PdfWriter
                writer=PdfWriter()
                for context in contexts:writer.append(BytesIO(render_document(context)),outline_item=context['group']+' '+context['phase']+' '+context['title'])
                result=BytesIO();writer.write(result);payload=result.getvalue()
                if publish:
                    last=event.reportbook_set.order_by('-version').first()
                    version=last.version+1 if last else 1
                    book=ReportBook.objects.create(event=event,version=version,manifest=dict(fingerprint=digest,title=filename(event,contexts),filename=filename(event,contexts,version),documents=[dict(kind=c['kind'],group=c['group'],phase=c['phase'],source=c['source']) for c in contexts]),issuer=request.user,payload=payload,sha256=sha256(payload).hexdigest())
            if publish:
                directory=query.get('directory',event.report_directory).strip() if request.user.is_superuser else ''
                if directory:
                    destination=Path(directory).expanduser()
                    if not destination.is_absolute():raise ValueError('保存地址须为主机上的绝对路径')
                    destination.mkdir(parents=True,exist_ok=True)
                    target=destination/(filename(event,contexts,book.version)+'.pdf')
                    temporary=target.with_suffix('.pdf.part');temporary.write_bytes(payload);temporary.replace(target)
                    if event.report_directory!=str(destination):
                        event.report_directory=str(destination);event.save(update_fields=['report_directory'])
                return redirect(f'/book/{book.pk}.pdf')
            return file_response(payload,filename(event,contexts))
    except (ValueError,OSError) as exc:
        return HttpResponse(str(exc),status=400)
