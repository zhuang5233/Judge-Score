from decimal import Decimal,InvalidOperation

FIELDS={'name':'姓名','unit':'单位','rank':'名次','score':'成绩','time':'时间','meeting':'赛事总名称','event':'独立比赛名称','discipline':'项目','group':'组别','bib':'号码'}


def default_layout():
    positions=[('name',75,55,145,18,24),('unit',65,82,165,16,18),('rank',70,111,55,16,22),('score',170,111,65,16,22),('time',170,160,95,14,16),('event',40,25,215,16,18),('discipline',40,140,85,14,16),('group',135,140,125,14,16),('bib',30,55,30,14,16),('meeting',15,7,267,16,18)]
    return dict(width=297,height=210,offset_x=0,offset_y=0,fields=[dict(key=k,x=x,y=y,width=w,height=h,font_size=size,align='center',bold=False,enabled=i<5) for i,(k,x,y,w,h,size) in enumerate(positions)])


def numeric(value,label,lower,upper):
    if isinstance(value,bool):raise ValueError(label+'须为数字')
    try:n=Decimal(str(value))
    except (InvalidOperation,TypeError,ValueError):raise ValueError(label+'须为数字')
    if not n.is_finite() or not lower<=n<=upper:raise ValueError(label+'超出允许范围')
    return float(n.quantize(Decimal('.01')))


def validate_layout(value):
    if not isinstance(value,dict) or set(value)!={'width','height','offset_x','offset_y','fields'}:raise ValueError('模板结构无效')
    result={key:numeric(value[key],label,lo,hi) for key,label,lo,hi in [('width','纸张宽度',50,600),('height','纸张高度',50,600),('offset_x','水平偏移',-30,30),('offset_y','垂直偏移',-30,30)]}
    rows=value['fields']
    if not isinstance(rows,list) or not 1<=len(rows)<=len(FIELDS):raise ValueError('字段数量无效')
    result['fields']=[];seen=set()
    for item in rows:
        if not isinstance(item,dict) or set(item)!={'key','x','y','width','height','font_size','align','bold','enabled'}:raise ValueError('字段结构无效')
        key=item['key']
        if key not in FIELDS or key in seen:raise ValueError('字段无效或重复')
        seen.add(key)
        if item['align'] not in ('left','center','right') or type(item['bold']) is not bool or type(item['enabled']) is not bool:raise ValueError('字段样式无效')
        field={k:item[k] for k in ('key','align','bold','enabled')}
        field.update({k:numeric(item[k],FIELDS[key]+label,lo,hi) for k,label,lo,hi in [('x','横坐标',0,600),('y','纵坐标',0,600),('width','宽度',3,600),('height','高度',3,600),('font_size','字号',6,100)]})
        if field['enabled']:
            if field['x']+result['offset_x']<0 or field['y']+result['offset_y']<0 or field['x']+result['offset_x']+field['width']>result['width'] or field['y']+result['offset_y']+field['height']>result['height']:raise ValueError(FIELDS[key]+'超出纸张范围')
        result['fields'].append(field)
    if seen==set(FIELDS)-{'meeting'}:
        result['fields'].append(next(f for f in default_layout()['fields'] if f['key']=='meeting'))
        seen.add('meeting')
    if seen!=set(FIELDS):raise ValueError('模板字段不完整')
    return result
