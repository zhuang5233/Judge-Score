import json
from io import BytesIO
from pathlib import Path
from PIL import Image,UnidentifiedImageError
from django.contrib.admin.views.decorators import staff_member_required
from django.db import transaction
from django.http import HttpResponse,JsonResponse,Http404
from django.shortcuts import get_object_or_404
from django.template.loader import render_to_string
from django.views.decorators.http import require_GET,require_POST
from django.views.decorators.clickjacking import xframe_options_sameorigin
from .models import Bulletin,CertificateTemplate,Round
from .printing import print_events
from .certificate_layout import FIELDS,default_layout,validate_layout
from .certificate_data import published_data

FONT=Path(__file__).parent/'static/competition/vendor/certificate-serif.otf'


def template_info(t,prefix=""):
    return dict(id=t.pk,event=t.event_id,name=t.name,layout=validate_layout(t.layout),revision=t.revision,background=f'{prefix}/certificate-template/{t.pk}/background/?v={t.revision}' if t.background else '')


def documents(r):
    from .report_center import catalog
    return [dict(key=item['key'],label=item['label'],round=item['round'].pk,group=item['round'].group,scope='overall' if item['kind']=='overall' else 'round',available=item['available'],reason=item['reason']) for item in catalog(r,include_starts=False)]


def selected_document(items,key):
    item=next((item for item in items if item['key']==key),None)
    if item is None:raise Http404('本比赛没有该成绩表')
    return item


def source_info(b,item):
    from django.utils import timezone
    from .report_center import print_group
    label=print_group(b.round)
    event=b.round.event
    meeting=event.meeting.title if event.meeting_id else event.title
    # Keep the edition's scores and identity keys intact when correcting a print label.
    variants={scope:{mode:[dict(row,group=label,meeting=meeting,event=event.title) for row in rows] for mode,rows in batch.items()}
              if batch is not None else None for scope,batch in published_data(b).items()}
    if variants[item['scope']] is None:raise ValueError('该版本尚未形成总成绩，请选择其他版本或分轮成绩')
    versions=[dict(id=v.pk,version=v.version,time=timezone.localtime(v.created).strftime('%m-%d %H:%M'),complete=v.content['complete']) for v in Bulletin.objects.filter(round_id=b.round_id).order_by('-version')]
    return dict(source=b.pk,version=b.version,complete=b.content['complete'],date=b.content['date'],variants=variants,document=item['key'],scope=item['scope'],label=item['label'],versions=versions)


def document_source(item,query):
    b=get_object_or_404(Bulletin,pk=query['source'],round_id=item['round']) if query.get('source') else Bulletin.objects.filter(round_id=item['round']).order_by('-version').first()
    if b is None:raise ValueError('该表尚无已公布成绩')
    return source_info(b,item)


def context(request,r):
    choices=documents(r)
    key=request.GET.get('doc')
    if key:
        item=selected_document(choices,key)
    else:
        key=f"{'overall' if request.GET.get('scope')=='overall' else 'results'}:{r.pk}"
        item=next((v for v in choices if v['key']==key and (v['available'] or request.GET.get('source'))),None)
        if item is None:
            same_group=[v for v in choices if v['group']==r.group]
            item=next((v for v in same_group if v['available']),next(iter(same_group),None))
    data=None;error=''
    if item:
        try:data=document_source(item,request.GET)
        except ValueError as exc:error=str(exc)
    prefix=getattr(request,'terminal_prefix','')
    available=CertificateTemplate.objects.filter(event__in=print_events(request.user))
    templates=list(available.select_related('event').order_by('-updated','-pk'))
    selected=get_object_or_404(available,pk=request.GET['template']) if request.GET.get('template') else next((t for t in templates if t.event_id==r.event_id),None)
    return dict(certificate=dict(prefix=prefix,round=r.pk,event=r.event_id,data=data,error=error,documents=choices,document=item['key'] if item else '',fields=FIELDS,templates=[{**template_info(t,prefix),'event_name':t.event.title} for t in templates],template=template_info(selected,prefix) if selected else dict(id=None,event=r.event_id,name='A4横向套打',layout=default_layout(),revision=0,background=''),defaults=dict(id=None,event=r.event_id,name='A4横向套打',layout=default_layout(),revision=0,background='')))


@staff_member_required
@require_GET
def data(request,pk):
    scope=print_events(request.user)
    r=get_object_or_404(Round.objects.select_related('event').filter(event__in=scope),pk=pk)
    item=selected_document(documents(r),request.GET.get('doc',f'results:{r.pk}'))
    try:return JsonResponse(document_source(item,request.GET))
    except ValueError as exc:return JsonResponse({'error':str(exc)},status=400)


@staff_member_required
@require_POST
@transaction.atomic
def templates(request,pk):
    scope=print_events(request.user)
    event=get_object_or_404(scope,pk=pk)
    old=get_object_or_404(CertificateTemplate.objects.select_for_update().filter(event__in=scope),pk=request.POST['id']) if request.POST.get('id') else None
    copy=request.POST.get('op')=='copy'
    if old and not copy and old.event_id!=event.pk:raise Http404
    if old and not copy and request.POST.get('revision')!=str(old.revision):return JsonResponse({'error':'模板已更新，请重新选择后再保存'},status=409)
    try:
        name=request.POST.get('name','').strip()
        if not name or len(name)>100:raise ValueError('模板名称为1至100字')
        layout=validate_layout(json.loads(request.POST['layout']))
        blob=bytes(old.background) if old else b'';mime=old.background_type if old else ''
        if request.POST.get('remove_background')=='1':blob=b'';mime=''
        upload=request.FILES.get('background')
        if upload:
            if upload.size>8*1024*1024:raise ValueError('定位底图最多8MB')
            blob=upload.read()
            try:
                im=Image.open(BytesIO(blob))
                if im.format not in ('PNG','JPEG') or im.width*im.height>40000000:raise ValueError('请上传PNG或JPEG底图，最多4000万像素')
                mime=Image.MIME[im.format];im.verify()
            except (OSError,SyntaxError,UnidentifiedImageError,Image.DecompressionBombError):raise ValueError('底图文件无法读取')
        t=CertificateTemplate(event=event) if copy or old is None else old
        t.name=name;t.layout=layout;t.background=blob;t.background_type=mime
        if t.pk:t.revision+=1
        t.save()
        return JsonResponse(template_info(t,getattr(request,"terminal_prefix","")))
    except (ValueError,KeyError) as exc:return JsonResponse({'error':str(exc)},status=400)


@staff_member_required
@require_POST
def remove_template(request,pk):
    scope=print_events(request.user)
    with transaction.atomic():
        t=get_object_or_404(CertificateTemplate.objects.select_for_update().filter(event__in=scope),pk=pk)
        if str(t.revision)!=request.POST.get('revision'):return JsonResponse({'error':'模板已更新，请刷新'},status=409)
        t.delete()
    return JsonResponse({'deleted':pk})


@staff_member_required
@require_GET
def background(request,pk):
    scope=print_events(request.user)
    t=get_object_or_404(CertificateTemplate,event__in=scope,pk=pk)
    if not t.background:raise Http404
    response=HttpResponse(bytes(t.background),content_type=t.background_type)
    response['Cache-Control']='no-store, private';response['X-Content-Type-Options']='nosniff'
    return response


def print_context(layout,rows,date_text):
    fields=[f for f in layout['fields'] if f['enabled']]
    if not fields:raise ValueError('请至少启用一个打印字段')
    pages=[]
    for row in rows:
        page=[]
        for field in fields:
            value=date_text if field['key']=='time' else row[field['key']]
            if not value.strip():raise ValueError(row['name']+'的'+FIELDS[field['key']]+'未填写，请补齐资料或关闭该字段')
            page.append(dict(field,x=field['x']+layout['offset_x'],y=field['y']+layout['offset_y'],value=value,label=FIELDS[field['key']],justify={'left':'flex-start','center':'center','right':'flex-end'}[field['align']]))
        pages.append(page)
    return dict(layout=layout,pages=pages)


def render_print(context,fmt):
    if not FONT.is_file():raise FileNotFoundError('缺少证书中文字体')
    from weasyprint import HTML
    from .pdf_fonts import embed_cid_fonts
    from weasyprint.formatting_structure.boxes import TextBox
    html=render_to_string('competition/certificate_print.html',{**context,'font_url':FONT.as_uri()})
    document=HTML(string=html).render()
    for page in document.pages:
        for box in page._page_box.descendants():
            if type(box).__name__!='AbsolutePlaceholder' or box.element is None or box.element.get('class')!='certificateValue':continue
            for child in box._box.descendants():
                if isinstance(child,TextBox) and (child.position_x<box.position_x-.5 or child.position_x+child.width>box.position_x+box.width+.5 or child.position_y<box.position_y-.5 or child.position_y+child.height>box.position_y+box.height+.5):raise ValueError(box.element.get('data-label')+'超出文本框，请加宽、加高或减小字号')
    if fmt=='html':return render_to_string('competition/certificate_print.html',{**context,'font_url':'/static/competition/vendor/certificate-serif.otf'})
    return document.write_pdf(finisher=embed_cid_fonts)


@staff_member_required
@require_POST
@xframe_options_sameorigin
def print_records(request,pk):
    scope=print_events(request.user)
    r=get_object_or_404(Round.objects.select_related('event').filter(event__in=scope),pk=pk)
    item=selected_document(documents(r),request.POST.get('doc',f'results:{r.pk}'))
    try:
        info=document_source(item,request.POST);variants=info['variants'];scope=request.POST['scope'];mode=request.POST['mode']
        if request.POST.get('doc') and scope!=info['scope']:raise ValueError('成绩表与打印范围不一致，请重新选择')
        if scope not in ('round','overall') or mode not in ('person','unit') or variants[scope] is None:raise ValueError('该版没有所选类型的成绩')
        by_key={row['key']:row for row in variants[scope][mode]}
        keys=json.loads(request.POST['keys'])
        if not isinstance(keys,list) or not keys or len(keys)>3000 or any(not isinstance(k,str) for k in keys) or len(set(keys))!=len(keys) or any(k not in by_key for k in keys):raise ValueError('待打印名单无效，请重新选择')
        date_text=request.POST.get('date_text','').strip()
        if not date_text or len(date_text)>80:raise ValueError('请设置本批证书时间，最多80字')
        layout=validate_layout(json.loads(request.POST['layout']))
        fmt=request.POST.get('format','pdf')
        if fmt not in ('html','pdf'):raise ValueError('打印格式无效')
        context=print_context(layout,[by_key[k] for k in keys],date_text)
        payload=render_print(context,fmt)
        response=HttpResponse(payload,content_type='text/html; charset=utf-8' if fmt=='html' else 'application/pdf')
        response['Cache-Control']='no-store, private'
        if fmt=='pdf':
            from django.utils.http import content_disposition_header
            response['Content-Disposition']=content_disposition_header(False,'证书套打.pdf')
        return response
    except (ValueError,KeyError,TypeError) as exc:return JsonResponse({'error':str(exc)},status=400)
