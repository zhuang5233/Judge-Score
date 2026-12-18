import json
from io import BytesIO
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from pypdf import PdfReader
from .models import Event,Round,Attempt,Scorecard,Bulletin,Registration
from .reports import freeze


class CertificateTests(TestCase):
    def setUp(self):
        self.host=User.objects.create_superuser('certificate-host')
        self.client.force_login(self.host)
        self.event=Event.objects.create(title='证书测试赛',venue='雪场',date='2026-12-07')
        self.round=Round.objects.create(event=self.event,discipline='AE',group='男子成年组',name='决赛',quota=0,basis='本场规程',phase='完赛')
        for n,(name,unit,score) in enumerate([('张明','甲队',63),('张明','乙队',63),('李零','丙队',0)],1):
            person=Registration.objects.create(event=self.event,discipline='AE',group=self.round.group,code=str(n),name=name,unit=unit,bib=str(n))
            a=Attempt.objects.create(round=self.round,registration=person,sequence=n,bib=str(n),name=name,unit=unit,code='bFF',dd=3,ramp='1',status='已公布',outcome='已确认',score=score)
            for seat in range(1,6):Scorecard.objects.create(attempt=a,seat=seat,values=['1','4','2'] if score else ['0','0','0'],operator=self.host)
        self.b=freeze(a,self.host)
        self.data_url=f'/round/{self.round.pk}/certificates/data/'
        self.pdf_url=f'/round/{self.round.pk}/certificates/print/'
        self.template_url=f'/event/{self.event.pk}/certificate-templates/'

    def data(self):return self.client.get(self.data_url,{'source':self.b.pk}).json()

    def payload(self):
        from .certificate_layout import default_layout
        return dict(source=self.b.pk,scope='round',mode='person',date_text='2026年12月07日',layout=json.dumps(default_layout()),keys=json.dumps([v['key'] for v in self.data()['variants']['round']['person'][:2]]))

    def test_workspace_has_certificate_entry_and_paper(self):
        response=self.client.get(f'/?page=certificates&round={self.round.pk}')
        self.assertContains(response,'certificateWorkbench')
        self.assertContains(response,'打印本张')
        self.assertContains(response,'下一位')

    def test_same_names_ties_and_zero_are_separate_frozen_records(self):
        rows=self.data()['variants']['round']['person']
        self.assertEqual([v['name'] for v in rows],['张明','张明','李零'])
        self.assertEqual([v['unit'] for v in rows],['甲队','乙队','丙队'])
        self.assertEqual([v['rank'] for v in rows],['1','1','3'])
        self.assertEqual(rows[2]['score'],'0.00')
        self.assertEqual(len({v['key'] for v in rows}),3)
        self.assertIn('certificates',self.b.content)

    def test_editing_current_identity_does_not_change_selected_old_version(self):
        Attempt.objects.filter(round=self.round,bib='1').update(name='新名字',unit='新单位')
        freeze(Attempt.objects.get(round=self.round,bib='1'),self.host)
        old=self.data()['variants']['round']['person'][0]
        self.assertEqual((old['name'],old['unit']),('张明','甲队'))

    def test_pdf_dimensions_records_and_time_match_selected_queue(self):
        response=self.client.post(self.pdf_url,self.payload())
        self.assertEqual(response.status_code,200,response.content[:100])
        pdf=PdfReader(BytesIO(response.content))
        self.assertEqual(len(pdf.pages),2)
        fonts=[ref.get_object()['/DescendantFonts'][0].get_object()
               for ref in pdf.pages[0]['/Resources']['/Font'].values()]
        self.assertIn('/CIDFontType0C',[f['/FontDescriptor']['/FontFile3']['/Subtype']
                                       for f in fonts if f['/Subtype']=='/CIDFontType0'])
        self.assertAlmostEqual(float(pdf.pages[0].mediabox.width),841.89,places=1)
        self.assertAlmostEqual(float(pdf.pages[0].mediabox.height),595.28,places=1)
        text=''.join(p.extract_text() for p in pdf.pages)
        for value in ('甲队','乙队','63.00','2026年12月07日'):self.assertIn(value,text)
        self.assertNotIn('丙队',text)
        self.assertEqual(response['X-Frame-Options'],'SAMEORIGIN')

    def test_print_html_contains_only_data_not_editor_or_background(self):
        data=self.payload();data['format']='html'
        response=self.client.post(self.pdf_url,data)
        self.assertEqual(response.status_code,200)
        self.assertContains(response,'2026年12月07日')
        self.assertNotContains(response,'certificateWorkbench')
        self.assertNotContains(response,'<img')

    def test_layout_rejects_off_paper_nonfinite_and_unknown_fields(self):
        from .certificate_layout import default_layout
        for field,value in [('x',400),('font_size',float('nan')),('key','not-a-field')]:
            data=self.payload();layout=default_layout();layout['fields'][0][field]=value;data['layout']=json.dumps(layout)
            self.assertEqual(self.client.post(self.pdf_url,data).status_code,400)

    def test_unknown_record_key_cannot_print_a_different_person(self):
        data=self.payload();data['keys']=json.dumps(['unknown'])
        self.assertEqual(self.client.post(self.pdf_url,data).status_code,400)

    def test_template_save_conflict_and_copy_do_not_require_reason(self):
        from .certificate_layout import default_layout
        from .models import CertificateTemplate
        data=dict(name='横向证书',layout=json.dumps(default_layout()))
        first=self.client.post(self.template_url,data);self.assertEqual(first.status_code,200)
        template=CertificateTemplate.objects.get();data.update(id=template.pk,revision=0,name='被旧页面覆盖')
        self.assertEqual(self.client.post(self.template_url,data).status_code,409)
        data.update(op='copy',name='横向副本')
        self.assertEqual(self.client.post(self.template_url,data).status_code,200)
        self.assertEqual(CertificateTemplate.objects.count(),2)

    def test_background_is_backed_up_but_not_in_print_pdf(self):
        from .certificate_layout import default_layout
        from .library import snapshot,restore_one
        from .models import CertificateTemplate
        from PIL import Image
        image_file=BytesIO();Image.new('RGB',(10,10),'white').save(image_file,format='PNG');image=image_file.getvalue()
        response=self.client.post(self.template_url,dict(name='带底图',layout=json.dumps(default_layout()),background=SimpleUploadedFile('paper.png',image,content_type='image/png')))
        self.assertEqual(response.status_code,200,response.content)
        t=CertificateTemplate.objects.get()
        self.assertEqual(self.client.get(f'/certificate-template/{t.pk}/background/').content,image)
        pdf=PdfReader(BytesIO(self.client.post(self.pdf_url,self.payload()).content))
        for page in pdf.pages:
            for x in page.get('/Resources').get('/XObject',{}).values():self.assertNotEqual(x.get_object().get('/Subtype'),'/Image')
        restore_one(snapshot(self.event))
        self.assertEqual(CertificateTemplate.objects.exclude(pk=t.pk).get().background,image)

    def test_old_archive_without_certificate_templates_still_restores(self):
        from .library import snapshot,restore_one
        tables=snapshot(self.event);tables.pop('certificatetemplate',None)
        restore_one(tables)
        self.assertEqual(Event.objects.count(),2)

    def test_other_event_template_cannot_be_overwritten(self):
        from .certificate_layout import default_layout
        from .models import CertificateTemplate
        other=Event.objects.create(title='其他比赛',venue='其他场地',date='2026-12-07')
        t=CertificateTemplate.objects.create(event=other,name='其他模板',layout=default_layout())
        data=dict(id=t.pk,revision=1,name='更改',layout=json.dumps(default_layout()))
        self.assertEqual(self.client.post(self.template_url,data).status_code,404)
        self.assertEqual(self.client.post(self.template_url,{**data,'op':'copy'}).status_code,200)

    def test_staff_cannot_read_records_or_save_or_print(self):
        staff=User.objects.create_user('certificate-judge',is_staff=True)
        self.client.force_login(staff)
        self.assertEqual(self.client.get(self.data_url,{'source':self.b.pk}).status_code,403)
        self.assertEqual(self.client.post(self.template_url,{}).status_code,403)
        self.assertEqual(self.client.post(self.pdf_url,{}).status_code,403)

    def test_deleting_event_cleans_templates(self):
        from .certificate_layout import default_layout
        from .models import CertificateTemplate
        CertificateTemplate.objects.create(event=self.event,name='待删除模板',layout=default_layout())
        self.assertEqual(self.client.post(f'/library/{self.event.pk}/delete/',{'confirm':'delete'}).status_code,302)
        self.assertFalse(CertificateTemplate.objects.exists())

    def test_oversized_text_is_rejected_for_every_page_and_both_outputs(self):
        from .certificate_layout import default_layout
        for fmt in ('html','pdf'):
            data=self.payload();layout=default_layout();layout['fields'][0]['width']=3;data.update(layout=json.dumps(layout),format=fmt)
            response=self.client.post(self.pdf_url,data)
            self.assertEqual(response.status_code,400)
            self.assertIn('超出文本框',response.json()['error'])

    def test_corrupt_background_is_a_validation_error(self):
        from .certificate_layout import default_layout
        image=b'\x89PNG\r\n\x1a\n'+b'broken image'
        response=self.client.post(self.template_url,dict(name='坏底图',layout=json.dumps(default_layout()),background=SimpleUploadedFile('paper.png',image,content_type='image/png')))
        self.assertEqual(response.status_code,400)

    def test_workspace_sets_csrf_cookie_before_first_save(self):
        from django.test import Client
        client=Client(enforce_csrf_checks=True);client.force_login(self.host)
        client.get(f'/?page=certificates&round={self.round.pk}')
        self.assertIn('csrftoken',client.cookies)
        from .certificate_layout import default_layout
        response=client.post(self.template_url,dict(name='首次保存',layout=json.dumps(default_layout())),HTTP_X_CSRFTOKEN=client.cookies['csrftoken'].value)
        self.assertEqual(response.status_code,200)

    def test_team_certificate_recipients_keep_members_units_and_team_score(self):
        from .models import TeamRoster
        r=Round.objects.create(event=self.event,group='混合团体',name='决赛',discipline='AET',quota=0,basis='规程',domestic_roster=True)
        members=[]
        for n in range(1,4):
            a=Attempt.objects.create(round=r,sequence=n,bib=f'1-{n}',team='1',member=n,name=f'成员{n}',unit=f'实际单位{n}',code='bFF',dd=3,ramp='1',status='已公布',outcome='已确认',score=30)
            members.append(dict(team='1',owner='报队单位',slot=str(n),bib=a.bib,name=a.name,gender='女' if n==1 else '男',unit=a.unit))
            for seat in range(1,6):Scorecard.objects.create(attempt=a,seat=seat,values=['1','4','2'],operator=self.host)
        TeamRoster.objects.create(event=self.event,discipline='AET',group=r.group,members=members,editor=self.host)
        b=freeze(a,self.host);result=self.client.get(f'/round/{r.pk}/certificates/data/',{'source':b.pk}).json()['variants']['round']
        self.assertEqual(result['unit'][0]['unit'],'报队单位')
        self.assertEqual([v['name'] for v in result['person']],['成员1','成员2','成员3'])
        self.assertEqual([v['unit'] for v in result['person']],['实际单位1','实际单位2','实际单位3'])
        self.assertEqual([v['score'] for v in result['person']],['90.00']*3)

    def test_pair_certificates_use_frozen_left_right_members_not_substitute(self):
        from .models import TeamRoster
        r=Round.objects.create(event=self.event,group='双人',name='决赛',discipline='AES',quota=0,basis='规程',domestic_roster=True,seats=7,precision='full',method='middle')
        members=[dict(team='01',owner='吉林',slot=slot,bib=f'01-{i}',name=f'姓名{i}',gender='女',unit='吉林') for i,slot in enumerate(['左','右','替补'],1)]
        roster=TeamRoster.objects.create(event=self.event,discipline='AES',group=r.group,members=members,editor=self.host)
        a=Attempt.objects.create(round=r,sequence=1,bib='01',name='姓名1／姓名2',unit='吉林',code='bFF',dd=3,ramp='1',status='已公布',outcome='已确认',score=126)
        for seat in range(1,8):Scorecard.objects.create(attempt=a,seat=seat,values=['1','4','2'] if seat<=4 else ['2']*5,operator=self.host)
        b=freeze(a,self.host);roster.members=[];roster.save()
        result=self.client.get(f'/round/{r.pk}/certificates/data/',{'source':b.pk}).json()['variants']['round']
        self.assertEqual([v['name'] for v in result['person']],['姓名1','姓名2'])
        self.assertEqual([v['score'] for v in result['person']],['126.00']*2)

    def test_overall_legacy_snapshot_keeps_qualification_identities(self):
        from .models import Advancement
        self.round.quota=1;self.round.save();qualification=freeze(Attempt.objects.get(round=self.round,bib='1'),self.host)
        final=Round.objects.create(event=self.event,discipline='AE',group=self.round.group,name='总决赛',quota=0,basis='规程')
        Advancement.objects.create(source=self.round,target=final,bulletin=qualification,units=['1'],operator=self.host,basis='规程')
        a=Attempt.objects.create(round=final,sequence=1,bib='1',name='张明',unit='甲队',code='bFF',dd=3,ramp='1',status='已公布',outcome='已确认',score=70)
        for seat in range(1,6):Scorecard.objects.create(attempt=a,seat=seat,values=['1','4','2'],operator=self.host)
        b=freeze(a,self.host);b.content.pop('certificates');b.save()
        Attempt.objects.filter(round=self.round,bib='2').update(unit='修改后的单位')
        data=self.client.get(f'/round/{final.pk}/certificates/data/',{'source':b.pk}).json()
        self.assertEqual([v['unit'] for v in data['variants']['overall']['person']],['甲队','乙队','丙队'])
        b.content['overall'][1]['score']='100';b.save()
        self.assertEqual(self.client.get(f'/round/{final.pk}/certificates/data/',{'source':b.pk}).status_code,400)

    def test_source_from_another_round_cannot_be_printed(self):
        r=Round.objects.create(event=self.event,group='女子',name='决赛',discipline='AE',quota=0,basis='规程')
        self.assertEqual(self.client.post(f'/round/{r.pk}/certificates/print/',self.payload()).status_code,404)

    def test_multi_jump_recipient_uses_one_latest_frozen_identity(self):
        self.round.jumps=2;self.round.save()
        first=Attempt.objects.get(round=self.round,bib='1')
        second=Attempt.objects.create(round=self.round,registration=first.registration,jump=2,sequence=1,bib='1',name='最新姓名',unit='最新单位',code='bFF',dd=3,ramp='1',status='已公布',outcome='已确认',score=70)
        for seat in range(1,6):Scorecard.objects.create(attempt=second,seat=seat,values=['1','4','2'],operator=self.host)
        b=freeze(second,self.host)
        rows=self.client.get(self.data_url,{'source':b.pk}).json()['variants']['round']['person']
        row=next(v for v in rows if v['bib']=='1')
        self.assertEqual((row['name'],row['unit']),('最新姓名','最新单位'))

    def test_overall_reuses_earlier_pair_certificate_members_without_live_roster(self):
        from .certificate_data import snapshot
        earlier=dict(event='赛',date='2026-12-07',discipline='AES',group='组',phase='预赛',members=[],rows=[dict(bib='2',team='',name='组合2',unit='队伍',jump=1,sequence=1)],standings=[dict(bib='2',name='组合2',rank=1,score='126')],overall=[])
        frozen_members=[dict(team='2',slot=slot,bib=str(i),name='正选'+str(i),unit='队伍',owner='队伍') for i,slot in enumerate(['左','右'],1)]
        earlier['certificates']=snapshot(earlier,{'预赛':earlier},frozen_members)
        final=dict(event='赛',date='2026-12-07',discipline='AES',group='组',phase='决赛',members=[],rows=[],standings=[],overall=[dict(phase='预赛',bib='2',name='组合2',rank=2,score='126')])
        result=snapshot(final,{'预赛':earlier,'决赛':final})
        self.assertEqual([v['name'] for v in result['overall']['person']],['正选1','正选2'])
        self.assertEqual([v['rank'] for v in result['overall']['person']],['2','2'])

    def test_team_member_uses_latest_complete_frozen_identity(self):
        from .certificate_data import records
        data=dict(event='赛',date='2026-12-07',discipline='AET',group='混团',phase='决赛',members=[],rows=[dict(bib='1-1',team='1',name='旧姓名',unit='旧单位',jump=1,sequence=1),dict(bib='1-1',team='1',name='新姓名',unit='新单位',jump=2,sequence=1)])
        result=records(data,[dict(bib='1',name='1',rank=1,score='90')])
        self.assertEqual([(v['name'],v['unit']) for v in result['person']],[('新姓名','新单位')])

    def another_group(self):
        r=Round.objects.create(event=self.event,discipline='AE',group='女子成年组',name='决赛',quota=0,basis='规程',phase='完赛')
        a=Attempt.objects.create(round=r,sequence=1,bib='8',name='王雪',unit='女子代表队',code='bFF',dd=3,ramp='1',status='已公布',outcome='已确认',score=54)
        for seat in range(1,6):Scorecard.objects.create(attempt=a,seat=seat,values=['1','3','2'],operator=self.host)
        return r,freeze(a,self.host)

    def test_certificate_documents_match_report_catalog_names_and_order(self):
        from .report_center import catalog
        self.another_group()
        Round.objects.create(event=self.event,discipline='AE',group='青年组',name='预赛',quota=6,basis='规程')
        response=self.client.get(f'/?page=certificates&round={self.round.pk}')
        items=response.context['certificate']['documents']
        expected=[(v['key'],v['label'],v['available']) for v in catalog(self.round) if v['kind']!='start']
        self.assertEqual([(v['key'],v['label'],v['available']) for v in items],expected)
        self.assertEqual(response.context['certificate']['document'],f'results:{self.round.pk}')
        self.assertContains(response,'成绩表')
        self.assertNotContains(response,'id="certificateScope"')

    def test_selecting_report_document_loads_that_groups_latest_snapshot(self):
        r,b=self.another_group()
        result=self.client.get(self.data_url,{'doc':f'results:{r.pk}'}).json()
        self.assertEqual(result['source'],b.pk)
        self.assertEqual(result['document'],f'results:{r.pk}')
        self.assertEqual(result['scope'],'round')
        self.assertEqual(result['variants']['round']['person'][0]['name'],'王雪')
        self.assertEqual([v['id'] for v in result['versions']],[b.pk])

    def test_selected_document_and_version_survive_page_refresh(self):
        r,b=self.another_group();a=Attempt.objects.get(round=r);a.score=60;a.save();new=freeze(a,self.host)
        response=self.client.get('/',{'page':'certificates','round':self.round.pk,'doc':f'results:{r.pk}','source':b.pk})
        state=response.context['certificate']
        self.assertEqual(state['data']['source'],b.pk)
        self.assertEqual(state['data']['variants']['round']['person'][0]['score'],'54.00')
        self.assertEqual([v['id'] for v in state['data']['versions']],[new.pk,b.pk])

    def test_overall_document_matches_report_total_and_does_not_fall_back(self):
        from .report_center import document
        result=self.client.get(self.data_url,{'doc':f'overall:{self.round.pk}'}).json()
        self.assertEqual(result['scope'],'overall')
        expected=[(v['rank'],v['identity']['name'],v['score']) for g in document(self.round,'overall')['groups'] for v in g['entries']]
        self.assertEqual([(int(v['rank']),v['name'],v['score']) for v in result['variants']['overall']['person']],expected)
        self.round.quota=1;self.round.save();b=freeze(Attempt.objects.get(round=self.round,bib='1'),self.host)
        self.round.quota=0;self.round.save();freeze(Attempt.objects.get(round=self.round,bib='1'),self.host)
        response=self.client.get(self.data_url,{'doc':f'overall:{self.round.pk}','source':b.pk})
        self.assertEqual(response.status_code,400)

    def test_print_selected_other_group_and_reject_mixed_sources(self):
        r,b=self.another_group();doc=f'results:{r.pk}'
        rows=self.client.get(self.data_url,{'doc':doc}).json()['variants']['round']['person']
        payload=self.payload();payload.update(doc=doc,source=b.pk,keys=json.dumps([rows[0]['key']]))
        response=self.client.post(self.pdf_url,payload);self.assertEqual(response.status_code,200)
        pdf=PdfReader(BytesIO(response.content));self.assertIn('王雪',pdf.pages[0].extract_text());self.assertNotIn('张明',pdf.pages[0].extract_text())
        self.assertEqual(self.client.post(self.pdf_url,{**payload,'source':self.b.pk}).status_code,404)
        self.assertEqual(self.client.post(self.pdf_url,{**payload,'scope':'overall'}).status_code,400)
        self.assertEqual(self.client.get(self.data_url,{'doc':f'start:{r.pk}'}).status_code,404)
