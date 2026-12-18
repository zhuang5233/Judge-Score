import json
from decimal import Decimal

KINDS={'AE':'个人','AET':'混合团体','AES':'双人同步'}


def records(data,standings,members=None):
    unit_records=[];people=[];complete_people=True
    discipline=data['discipline'];members=data['members'] if members is None else members
    for ranked in standings:
        if ranked['rank'] is None or ranked['score'] in ('',None):continue
        bib=ranked['bib']
        rows=[row for row in data['rows'] if (row['team'] if discipline=='AET' else row['bib'])==bib]
        if not rows:raise ValueError('该版成绩缺少参赛身份明细')
        identity=max(rows,key=lambda row:(row['jump'],row['sequence']))
        common=dict(rank=str(ranked['rank']),score=format(Decimal(str(ranked['score'])),'.2f'),time=data['date'],event=data['event'],discipline=KINDS[discipline],group=data['group'])
        key=[discipline,data['group'],data['phase'],bib]
        owner={m.get('team_name') or m['owner'] for m in members if m['team']==bib}
        unit=next(iter(owner)) if discipline=='AET' and len(owner)==1 else identity['unit']
        record=dict(common,key=json.dumps(key,ensure_ascii=False),name=ranked['name'] if discipline=='AET' else identity['name'],unit=unit,bib=bib)
        unit_records.append(record)
        if discipline=='AE':people.append(dict(record));continue
        if discipline=='AET':
            unique={}
            for row in sorted(rows,key=lambda x:(x['jump'],x['sequence'])):unique[row['bib']]=row
            for row in unique.values():people.append(dict(common,key=json.dumps(key+[row['bib']],ensure_ascii=False),name=row['name'],unit=row['unit'],bib=row['bib']))
        else:
            pair=[m for m in members if m['team']==bib and m['slot'] in ('左','右')]
            if len(pair)!=2:complete_people=False;continue
            for row in sorted(pair,key=lambda x:x['slot']=='右'):
                people.append(dict(common,key=json.dumps(key+[row['slot'],row['bib']],ensure_ascii=False),name=row['name'],unit=row['unit'],bib=row['bib']))
    return dict(unit=unit_records,person=people if complete_people else [])


def snapshot(data,sources,members=None):
    result={'round':records(data,data['standings'],members),'overall':None}
    if data['overall']:
        result['overall']={'unit':[],'person':[]};complete_people=True
        for ranked in data['overall']:
            if ranked['rank'] is None or ranked['score'] in ('',None):continue
            source=sources[ranked['phase']]
            if source is not data and 'certificates' in source:
                prefix=[source['discipline'],source['group'],source['phase'],ranked['bib']]
                frozen=source['certificates']['round']
                batch={mode:[dict(row,rank=str(ranked['rank']),score=format(Decimal(str(ranked['score'])),'.2f')) for row in frozen[mode] if json.loads(row['key'])[:4]==prefix] for mode in ('unit','person')}
                if len(batch['unit'])!=1:raise ValueError('该版总成绩缺少对应证书身份')
            else:
                batch=records(source,[ranked],members if source is data else None)
            result['overall']['unit'].extend(batch['unit']);result['overall']['person'].extend(batch['person'])
            if batch['unit'] and not batch['person']:complete_people=False
        if not complete_people:result['overall']['person']=[]
    return result


def published_data(bulletin):
    data=bulletin.content
    if 'certificates' in data:return data['certificates']
    # Legacy editions keep their own rows; only matching qualification snapshots may fill earlier stages.
    from .models import Advancement
    sources={data['phase']:data};pending=[bulletin.round];seen={bulletin.round_id}
    while pending:
        target=pending.pop(0)
        for link in Advancement.objects.filter(target=target).select_related('source','bulletin'):
            if link.source_id not in seen:
                seen.add(link.source_id);pending.append(link.source);sources[link.bulletin.content['phase']]=link.bulletin.content
    for row in data['overall']:
        if row['phase'] not in sources:raise ValueError('该版总成绩缺少对应阶段快照，请使用可完整对应的成绩版本')
        candidates=sources[row['phase']]['standings']
        if not any(v['bib']==row['bib'] and v['name']==row['name'] and str(v['score'])==str(row['score']) for v in candidates):raise ValueError('旧版总成绩与阶段快照不一致，请重新公布后打印')
    return snapshot(data,sources)
