from io import BytesIO
from tempfile import TemporaryDirectory
from django.contrib.auth.models import User
from django.test import TestCase
from pypdf import PdfReader
from .models import Attempt,Bulletin,Event,Registration,ReportBook,Round,Scorecard
from .reports import freeze


class ReportCenterTests(TestCase):
    def setUp(self):
        self.host=User.objects.create_superuser('report-host')
        self.client.force_login(self.host)
        self.event=Event.objects.create(title='样表验证赛',venue='莲花山',date='2026-12-06')
        self.round=Round.objects.create(event=self.event,group='男子成年组',name='预赛',discipline='AE',phase='完赛',quota=1,next_phase='决赛',basis='本场规程')
        self.final=Round.objects.create(event=self.event,group=self.round.group,name='决赛',discipline='AE',quota=0,basis='本场规程')
        person=Registration.objects.create(event=self.event,discipline='AE',group=self.round.group,code='2538222',fis='2538222',birth_year=2005,name='DION Gabriel',unit='CAN',bib='21')
        self.a=Attempt.objects.create(round=self.round,registration=person,sequence=1,bib='21',name=person.name,unit=person.unit,code='bFdFdF',dd='5.1000',ramp='3',status='已公布',outcome='已确认',score='133.62')
        values=[['1.8','4.1','2.7'],['1.8','4.1','2.7'],['2.0','4.0','2.7'],['1.9','4.1','2.8'],['2.0','4.2','2.8']]
        for n,parts in enumerate(values,1): Scorecard.objects.create(attempt=self.a,seat=n,values=parts,operator=self.host)
        self.b=freeze(self.a,self.host)
        self.round.startlist_set.create(version=1,issuer=self.host,content={"draw":{"order":[self.a.bib]}})
        self.url=f'/event/{self.event.pk}/reports/'

    def test_legacy_print_uses_verified_event_age_without_changing_entries(self):
        from .models import Meeting
        from .report_center import document
        m=Meeting.objects.create(title="冬季赛",age_groups=["U14","U19"],athletes={"2538222":{"age":"U14"}})
        self.event.meeting=m
        self.event.title="U14 规定动作比赛"
        self.event.save()
        self.event.round_set.update(group="男子")
        self.event.registration_set.update(group="男子")
        self.round.refresh_from_db()
        for page,kind in (("reports","results"),("start-orders","start"),("athlete-confirmation","confirm"),("bib-assignment","bib")):
            response=self.client.get("/",{"page":page,"round":self.round.pk})
            self.assertContains(response,"男子U14")
            self.assertEqual(document(self.round,kind)["group"],"男子U14")
        cert=self.client.get(f"/round/{self.round.pk}/certificates/data/").json()
        self.assertEqual(cert["variants"]["round"]["person"][0]["group"],"男子U14")
        pdf=self.client.get(self.url,{"doc":f"results:{self.round.pk}"})
        self.assertIn("男子U14",PdfReader(BytesIO(pdf.content)).pages[0].extract_text().replace(" ",""))
        self.assertEqual(self.event.registration_set.get().group,"男子")
        self.round.refresh_from_db()
        self.assertEqual(self.round.group,"男子")
        m.athletes["2538222"]["age"]="U19"
        m.save()
        self.round.refresh_from_db()
        self.assertEqual(document(self.round,"start")["group"],"男子")
        self.event.round_set.update(group="男子U19")
        self.round.refresh_from_db()
        self.assertEqual(document(self.round,"start")["group"],"男子U19")

    def test_competition_name_on_each_preview_and_export_page(self):
        from .models import Meeting
        self.event.meeting=Meeting.objects.create(title='青少年锦标赛')
        self.round.quota=0
        self.round.save()
        freeze(self.a,self.host)
        Registration.objects.create(event=self.event,discipline='AE',group=self.round.group,
                                    code='second',name='张三',unit='另一队')
        docs=[f'{kind}:{self.round.pk}' for kind in ('start','results','overall','confirm','bib')]
        for title in ('U14 规定动作比赛','U14 自选动作比赛'):
            self.event.title=title
            self.event.save()
            with self.subTest(title=title):
                preview=self.client.get(self.url,{'doc':docs})
                exported=self.client.post(self.url,{'doc':docs,'op':'publish'},follow=True)
                for response in (preview,exported):
                    self.assertEqual(response.status_code,200)
                    pages=PdfReader(BytesIO(response.content)).pages
                    self.assertEqual(len(pages),7)
                    for page in pages:
                        text=page.extract_text().replace(' ','')
                        self.assertEqual(text.count('青少年锦标赛'),1)
                        self.assertEqual(text.count(title.replace(' ','')),1)

    def test_standalone_and_matching_report_titles_appear_once(self):
        from .models import Meeting
        for meeting in (None,Meeting.objects.create(title=self.event.title)):
            self.event.meeting=meeting
            self.event.save()
            preview=self.client.get(self.url,{'doc':f'start:{self.round.pk}'})
            text=PdfReader(BytesIO(preview.content)).pages[0].extract_text()
            self.assertEqual(text.count(self.event.title),1)

    def test_empty_group_never_previews_another_groups_results(self):
        r=Round.objects.create(event=self.event,discipline="AE",group="女子U14",name="决赛",quota=0,basis="规程")
        response=self.client.get("/",{"page":"reports","round":r.pk})
        self.assertEqual(response.context["report_default"],"")
        cert=self.client.get("/",{"page":"certificates","round":r.pk})
        self.assertIsNone(cert.context["certificate"]["data"])

    def test_catalog_has_only_three_kinds_and_keeps_rounds_separate(self):
        from .report_center import catalog
        rows=catalog(self.round)
        self.assertEqual({v['kind'] for v in rows},{'start','results','overall'})
        self.assertEqual(sum(v['kind']=='results' for v in rows),2)
        self.assertTrue(next(v for v in rows if v['key']==f'results:{self.round.pk}')['available'])
        self.assertFalse(next(v for v in rows if v['key']==f'results:{self.final.pk}')['available'])

    def test_sample_result_uses_integrated_judge_rows(self):
        from .report_center import document,render_document
        context=document(self.round,'results')
        row=context['groups'][0]['entries'][0]['jumps'][0]
        self.assertEqual([line['effective'] for line in row['lines'][:3]],['5.7','12.3','8.2'])
        self.assertEqual(row['total'],'26.2')
        self.assertEqual(row['score'],'133.62')
        html=render_document(context,fmt='html')
        for text in ('J1','J5','Air','Form','LDG','DION Gabriel','2005','133.62'):
            self.assertIn(text,html)
        self.assertNotIn('2538222',html)
        self.assertNotIn('FIS 编号',html)
        self.assertIn('<th class="jumpCode">动作代码</th><th class="num">DD</th><th>总分</th>',html)
        self.assertNotIn('逐跳裁判明细',html)
        self.assertNotIn('规则依据',html)
        payload=render_document(context)
        pdf=PdfReader(BytesIO(payload))
        self.assertAlmostEqual(float(pdf.pages[0].mediabox.width),595.28,places=1)
        self.assertIn('133.62',pdf.pages[0].extract_text())

    def test_finished_single_round_does_not_require_the_future_final(self):
        with TemporaryDirectory() as directory:
            response=self.client.post(self.url,{'op':'publish','doc':[f'results:{self.round.pk}'],'directory':directory})
        self.assertEqual(response.status_code,302)
        saved=ReportBook.objects.get()
        pdf=PdfReader(BytesIO(bytes(saved.payload)))
        text='\n'.join(p.extract_text() for p in pdf.pages)
        self.assertIn('133.62',text)
        self.assertNotIn('成绩册',text)
        self.assertNotIn('赛事资料与规程',text)
        self.assertEqual(len(saved.manifest['documents']),1)

    def test_preview_has_no_published_file_side_effect_and_no_extra_sheet(self):
        response=self.client.get(self.url,{'doc':f'results:{self.round.pk}'})
        self.assertEqual(response.status_code,200)
        self.assertFalse(ReportBook.objects.exists())
        self.assertEqual(Attempt.objects.get(pk=self.a.pk).status,'已公布')
        text='\n'.join(p.extract_text() for p in PdfReader(BytesIO(response.content)).pages)
        self.assertNotIn('纸面签字',text)

    def test_unfinished_result_can_preview_but_cannot_be_formally_published(self):
        Attempt.objects.create(round=self.round,sequence=2,bib='22',name='未出场',code='bFF',dd=3,ramp='1')
        self.assertEqual(self.client.get(self.url,{'doc':f'results:{self.round.pk}'}).status_code,200)
        with TemporaryDirectory() as directory:
            self.assertEqual(self.client.post(self.url,{'op':'publish','doc':[f'results:{self.round.pk}'],'directory':directory}).status_code,409)
        self.assertFalse(ReportBook.objects.exists())

    def test_repeated_export_is_idempotent_and_old_pdf_stays_frozen(self):
        with TemporaryDirectory() as directory:
            data={'op':'publish','doc':[f'results:{self.round.pk}'],'directory':directory}
            first=self.client.post(self.url,data)
            self.assertEqual(first.status_code,302)
            original=self.client.get(first.url).content
            pdf=PdfReader(BytesIO(original))
            for ref in pdf.pages[0]['/Resources']['/Font'].values():
                font=ref.get_object()['/DescendantFonts'][0].get_object()
                if font['/Subtype']=='/CIDFontType0':
                    self.assertEqual(font['/FontDescriptor']['/FontFile3']['/Subtype'],'/CIDFontType0C')
            self.assertEqual(self.client.post(self.url,data).url,first.url)
            self.event.venue='新场地';self.event.save()
            later=self.client.post(self.url,data)
            self.assertNotEqual(later.url,first.url)
            self.assertEqual(self.client.get(first.url).content,original)

    def test_cross_event_document_is_rejected(self):
        other=Event.objects.create(title='其他比赛',venue='其他场地',date='2026-12-06')
        round_obj=Round.objects.create(event=other,discipline='AE',group='女子',name='决赛',quota=0,basis='规程')
        self.assertEqual(self.client.get(self.url,{'doc':f'results:{round_obj.pk}'}).status_code,404)

    def test_report_page_is_a_three_type_catalog_and_pdf_preview(self):
        response=self.client.get(f'/?page=reports&round={self.round.pk}')
        self.assertContains(response,'id="reportPreview"')
        self.assertContains(response,'导出 PDF',count=1)
        self.assertNotContains(response,'下载文件')
        self.assertContains(response,'class="reportCatalog"')
        self.assertNotContains(response,'整场成绩册')
        self.assertNotContains(response,'已发布分轮成绩')
        self.assertNotContains(response,'附纸面签字栏')
        self.assertContains(response,'data-report="results:'+str(self.round.pk)+'"')

    def test_dnf_is_last_in_its_own_final_before_earlier_eliminations(self):
        from .models import Advancement
        first=self.round
        first.name="决赛第1轮"
        first.quota=2
        first.next_phase="决赛第2轮"
        first.save()
        self.final.name=first.next_phase
        self.final.save()
        def publish(stage,sequence,bib,score):
            a=Attempt.objects.create(round=stage,sequence=sequence,bib=bib,name=bib,unit="甲",code="bFF",
                                     dd="3.15",ramp="1",status="已公布",outcome="DNF" if score is None else "已确认",score=score)
            return freeze(a,self.host)
        publish(first,2,"22","100.00")
        publish(first,3,"23","80.00")
        b=publish(first,4,"24",None)
        self.assertEqual(b.content["standings"][-1]["rank"],4)
        Advancement.objects.create(source=first,target=self.final,bulletin=b,units=["21","22"],operator=self.host,basis="测试")
        publish(self.final,1,"22",None)
        b=publish(self.final,2,"21","99.00")
        self.assertEqual([(row["bib"],row["rank"]) for row in b.content["overall"]],
                         [("21",1),("22",2),("23",3),("24",4)])

    def test_final_dnf_in_print_and_public_standings(self):
        from .models import Advancement, PublicFeed
        from .public_snapshot import build_snapshot
        from .report_center import document,render_document
        Advancement.objects.create(source=self.round,target=self.final,bulletin=self.b,units=['21'],operator=self.host,basis='测试')
        a=Attempt.objects.create(round=self.final,sequence=1,bib='21',name=self.a.name,unit='CAN',code='bFF',
                                 dd='3.15',ramp='3',status='已公布',outcome='DNF')
        b=freeze(a,self.host)
        self.assertEqual(b.content['overall'][0]['rank'],1)
        for kind in ('results','overall'):
            context=document(self.final,kind)
            self.assertEqual(context['groups'][0]['entries'][0]['rank'],1)
            pdf=PdfReader(BytesIO(render_document(context)))
            self.assertIn('DNF',pdf.pages[0].extract_text())
        stage=build_snapshot(PublicFeed(event=self.event,enabled=True),graphics=True)['rounds'][-1]
        self.assertEqual(stage['rows'][0]['outcome'],'DNF')
        for field in ('standings','overall'):
            self.assertEqual((stage[field][0]['rank'],stage[field][0]['score']),(1,''))

    def test_total_results_keep_earlier_stage_and_use_a_separate_form(self):
        from .models import Advancement
        from .report_center import document,render_document
        Advancement.objects.create(source=self.round,target=self.final,bulletin=self.b,units=['21'],operator=self.host,basis='测试')
        a=Attempt.objects.create(round=self.final,sequence=1,bib='21',name=self.a.name,unit='CAN',code='bFdFdF',dd='5.1000',ramp='3',status='已公布',outcome='已确认',score='133.62')
        for c in self.a.scorecard_set.all():Scorecard.objects.create(attempt=a,seat=c.seat,values=c.values,operator=self.host)
        b=freeze(a,self.host)
        context=document(self.final,'overall')
        self.assertEqual(context['count'],1)
        html=render_document(context,fmt='html')
        self.assertIn('总成绩',html)
        self.assertNotIn('<th>J1</th>',html)
        self.assertIn('133.62',html)

    def test_team_result_keeps_three_members_in_the_team(self):
        from .report_center import document,render_document
        r=Round.objects.create(event=self.event,group='混合团体',name='决赛',discipline='AET',quota=0,basis='规程')
        for n in range(1,4):
            a=Attempt.objects.create(round=r,sequence=n,bib=f'1-{n}',team='1',member=n,name=f'团体成员{n}',unit='代表队',code='bFF',dd=3,ramp='1',status='已公布',outcome='已确认',score=10*n)
            for seat in range(1,6):Scorecard.objects.create(attempt=a,seat=seat,values=['1','4','2'],operator=self.host)
        freeze(a,self.host)
        context=document(r,'results')
        self.assertEqual(len(context['groups'][0]['entries'][0]['jumps']),3)
        self.assertEqual(context['groups'][0]['entries'][0]['score'],'60.00')
        html=render_document(context,fmt='html')
        for n in range(1,4):self.assertIn(f'团体成员{n}',html)

    def test_sync_result_uses_action_and_sync_components_in_the_same_form(self):
        from .report_center import document,render_document
        self.round.discipline='AES';self.round.seats=7;self.round.precision='full';self.round.method='middle';self.round.save()
        self.a.scorecard_set.all().delete()
        for seat in range(1,8):
            Scorecard.objects.create(attempt=self.a,seat=seat,values=['1','4','2'] if seat<=4 else ['2']*5,operator=self.host)
        freeze(self.a,self.host)
        context=document(self.round,'results')
        lines=context['groups'][0]['entries'][0]['jumps'][0]['lines']
        self.assertEqual(len(lines),8)
        self.assertTrue(all(len(line['cells'])==7 for line in lines))
        html=render_document(context,fmt='html')
        for word in ('J7','起跳','旋转','滑出'):self.assertIn(word,html)

    def test_tie_column_shows_the_deciding_component_only_for_equal_scores(self):
        from .report_center import tie_values
        rows=[dict(bib='1',score='132.09',tie=['25.9','12.6','7.5','-5.1']),dict(bib='2',score='132.09',tie=['25.9','12.3','8.0','-5.1']),dict(bib='3',score='133.62',tie=['26.2','12.3','8.2','-5.1'])]
        self.assertEqual(tie_values(rows),{'1':'12.6','2':'12.3'})

    def test_round_score_override_is_visible_with_the_original_jump_score(self):
        from .report_center import document,render_document
        self.round.result_overrides={'21':{'score':'150.50'}};self.round.save()
        freeze(self.a,self.host)
        html=render_document(document(self.round,'results'),fmt='html')
        self.assertIn('150.50',html)
        self.assertIn('133.62',html)

    def test_team_dns_uses_its_own_identity_and_total_keeps_member_rows(self):
        from .report_center import document,render_document
        r=Round.objects.create(event=self.event,group='混团身份',name='决赛',discipline='AET',quota=0,basis='规程')
        for n in range(1,4):
            person=Registration.objects.create(event=self.event,discipline='AET',group=r.group,code=f'M{n}',fis=f'FIS{n}',birth_year=2000+n,bib=f'1-{n}',name=f'独立成员{n}',unit=f'单位{n}')
            a=Attempt.objects.create(round=r,sequence=n,bib=person.bib,registration=person,team='1',member=n,name=person.name,unit=person.unit,code='bFF',dd=3,ramp='1',status='已公布',outcome='退赛' if n==2 else '已确认',score=None if n==2 else 30)
            if n!=2:
                for seat in range(1,6):Scorecard.objects.create(attempt=a,seat=seat,values=['1','4','2'],operator=self.host)
        freeze(a,self.host)
        html=render_document(document(r,'results'),fmt='html')
        empty=html.split('<tr class="blankResult">')[1].split('</tr>')[0]
        self.assertNotIn('FIS2',empty)
        self.assertIn('2002',empty)
        total=render_document(document(r,'overall'),fmt='html')
        for n in range(1,4):
            self.assertNotIn(f'FIS{n}',total)
            self.assertIn(str(2000+n),total)
            self.assertIn(f'独立成员{n}',total)

    def test_best_score_tie_uses_the_same_jump_as_ranking(self):
        from .report_center import document
        self.final.jumps=2;self.final.save()
        for jump_no,air,landing,dd,code in [(1,'1','2','3.5000','bFF'),(2,'2','2.1','3.0247','bFdF')]:
            a=Attempt.objects.create(round=self.final,sequence=1,jump=jump_no,bib='21',name='同分选手',unit='代表队',code=code,dd=dd,ramp='1',status='已公布',outcome='已确认',score='73.50')
            for seat in range(1,6):Scorecard.objects.create(attempt=a,seat=seat,values=[air,'4',landing],operator=self.host)
        freeze(a,self.host)
        rows=document(self.final,'overall')['groups'][0]['entries'][0]['jumps']
        self.assertEqual([row['code'] for row in rows],['bFdF'])

    def test_same_name_events_do_not_overwrite_files_in_the_same_folder(self):
        with TemporaryDirectory() as directory:
            self.assertEqual(self.client.post(self.url,{'op':'publish','doc':[f'results:{self.round.pk}'],'directory':directory}).status_code,302)
            from pathlib import Path
            first=next(Path(directory).glob('*.pdf'));original=first.read_bytes()
            event=Event.objects.create(title=self.event.title,venue=self.event.venue,date=self.event.date)
            r=Round.objects.create(event=event,group=self.round.group,name=self.round.name,discipline='AE',quota=1,basis='规程',phase='完赛')
            a=Attempt.objects.create(round=r,sequence=1,bib='21',name='第二场选手',unit='单位',code='bFF',dd=3,ramp='1',status='已公布',outcome='已确认',score=20)
            freeze(a,self.host)
            self.assertEqual(self.client.post(f'/event/{event.pk}/reports/',{'op':'publish','doc':[f'results:{r.pk}'],'directory':directory}).status_code,302)
            self.assertEqual(len(list(Path(directory).glob('*.pdf'))),2)
            self.assertEqual(first.read_bytes(),original)

    def test_template_revision_creates_a_new_file_without_changing_old_pdf(self):
        from pathlib import Path
        from django.test import override_settings
        template=Path(__file__).parent/'templates/competition/report_document.html'
        modified=template.read_text().replace('</style>','.reportHeader h1{font-size:13pt}</style>')
        with TemporaryDirectory() as directory:
            data={'op':'publish','doc':[f'results:{self.round.pk}'],'directory':directory}
            first=self.client.post(self.url,data);original=self.client.get(first.url).content
            engine=[{'BACKEND':'django.template.backends.django.DjangoTemplates','OPTIONS':{'loaders':[('django.template.loaders.locmem.Loader',{'competition/report_document.html':modified}),'django.template.loaders.app_directories.Loader']}}]
            with override_settings(TEMPLATES=engine):later=self.client.post(self.url,data)
            self.assertNotEqual(later.url,first.url)
            self.assertEqual(self.client.get(first.url).content,original)

    def test_archive_before_report_directory_field_still_restores(self):
        from .library import snapshot,restore_one
        tables=snapshot(self.event)
        del tables['event'][0]['report_directory']
        restore_one(tables)
        restored=Event.objects.exclude(pk=self.event.pk).get()
        self.assertEqual(restored.title,self.event.title)
        self.assertEqual(restored.report_directory,'')

    def test_total_results_keep_each_dns_when_another_jump_has_a_score(self):
        from .report_center import document,render_document
        for dns_jump in (1,2):
            with self.subTest(dns_jump=dns_jump):
                r=Round.objects.create(event=self.event,group=f'累计组{dns_jump}',name='决赛',discipline='AE',quota=0,jumps=2,aggregation='sum',basis='规程')
                for jump_no in (1,2):
                    a=Attempt.objects.create(round=r,sequence=1,jump=jump_no,bib='1',name='累计选手',unit='代表队',code='bFF',dd=3,ramp='1',status='已公布',outcome='DNS' if jump_no==dns_jump else '已确认',score=None if jump_no==dns_jump else 63)
                    if jump_no!=dns_jump:
                        for seat in range(1,6):Scorecard.objects.create(attempt=a,seat=seat,values=['1','4','2'],operator=self.host)
                freeze(a,self.host)
                html=render_document(document(r,'overall'),fmt='html')
                self.assertIn('<span class="exception">DNS</span>',html)
                self.assertIn('63.00',html)

    def test_cross_unit_team_header_uses_owner_while_members_keep_actual_units(self):
        from .models import TeamRoster
        from .report_center import document
        r=Round.objects.create(event=self.event,group='跨单位混团',name='决赛',discipline='AET',quota=0,basis='规程',domestic_roster=True)
        members=[]
        for n in range(1,4):
            a=Attempt.objects.create(round=r,sequence=n,bib=f'1-{n}',team='1',member=n,name=f'成员{n}',unit=f'实际单位{n}',code='bFF',dd=3,ramp='1',status='已公布',outcome='已确认',score=30)
            members.append(dict(team='1',owner='报队单位',slot=str(n),bib=a.bib,name=a.name,gender='女' if n==1 else '男',unit=a.unit))
            for seat in range(1,6):Scorecard.objects.create(attempt=a,seat=seat,values=['1','4','2'],operator=self.host)
        TeamRoster.objects.create(event=self.event,discipline='AET',group=r.group,members=members,editor=self.host)
        freeze(a,self.host)
        for kind in ('results','overall'):
            entry=document(r,kind)['groups'][0]['entries'][0]
            self.assertEqual(entry['identity']['unit'],'报队单位')
            self.assertEqual([v['unit'] for v in entry['jumps']],['实际单位1','实际单位2','实际单位3'])

    def test_official_and_course_blocks_are_not_duplicated_when_moved_to_next_page(self):
        from copy import deepcopy
        from .models import Official,VenueMeasure
        from .report_center import document,render_document
        for category,position in [('仲裁委员会','技术代表'),('仲裁委员会','裁判长'),('仲裁委员会','竞赛长'),('赛事官员','场地长')]+[('评分裁判',f'J{n}') for n in range(1,6)]:
            Official.objects.create(event=self.event,category=category,position=position,name='姓名',unit='单位')
        for n in range(5):VenueMeasure.objects.create(event=self.event,section=f'跳台{n}',height=3.5,slope=65)
        context=document(self.round,'results');row=context['groups'][0]['entries'][0]
        context['groups']=[dict(label='晋级决赛第1轮',entries=[deepcopy(row) for _ in range(6)]),dict(label='未晋级',entries=[deepcopy(row) for _ in range(3)])]
        pdf=PdfReader(BytesIO(render_document(context)))
        text=''.join(p.extract_text() for p in pdf.pages)
        self.assertEqual(text.count('技术代表'),1)
        self.assertEqual(text.count('场地技术数据'),1)
        self.assertEqual(text.count('评分裁判'),1)

    def test_seven_seat_pdf_keeps_the_rightmost_column_inside_a4_margins(self):
        from .report_center import document,render_document
        self.round.discipline='AES';self.round.seats=7;self.round.precision='full';self.round.method='middle';self.round.save()
        self.a.scorecard_set.all().delete()
        for seat in range(1,8):Scorecard.objects.create(attempt=self.a,seat=seat,values=['1','4','2'] if seat<=4 else ['2']*5,operator=self.host)
        freeze(self.a,self.host)
        pdf=PdfReader(BytesIO(render_document(document(self.round,'results'))));positions=[]
        def visit(text,cm,tm,font,size):
            if text.strip()=='Tie':positions.append(tm[4]*cm[0]+tm[5]*cm[2]+cm[4])
        pdf.pages[0].extract_text(visitor_text=visit)
        self.assertTrue(positions)
        self.assertLess(max(positions),572)

    def test_multiround_dns_shows_both_rounds_without_an_empty_total(self):
        from .report_center import document,render_document
        r=Round.objects.create(event=self.event,group='异常多跳',name='预赛',discipline='AE',quota=0,jumps=2,basis='规程')
        for jump_no in (1,2):
            a=Attempt.objects.create(round=r,sequence=1,jump=jump_no,bib='1',name='未出发选手',unit='代表队',code='bFF',dd=3,ramp='1',status='已公布',outcome='DNS')
        freeze(a,self.host)
        pdf=PdfReader(BytesIO(render_document(document(r,'results'))))
        text=''.join(p.extract_text() for p in pdf.pages)
        self.assertIn('第一轮',text)
        self.assertIn('第二轮',text)
        self.assertNotIn('预赛第',text)
        self.assertEqual(text.count('未出发选手'),1)
        self.assertNotIn('总分（取最佳）',text)

    def test_two_round_exports_list_each_athlete_once_and_print_the_ranked_total(self):
        self.round.jumps=2
        self.round.save()
        positions={1:2,2:1}
        other=Registration.objects.create(event=self.event,discipline='AE',group=self.round.group,
                                          code='other',bib='22',name='两轮测试选手',unit='另一队')
        for person,index,scores in [(self.a.registration,0,['133.62','96.60']),(other,1,['118.20','100.20'])]:
            for jump_no,score in enumerate(scores,1):
                a,_=Attempt.objects.update_or_create(round=self.round,jump=jump_no,bib=person.bib,defaults=dict(
                    registration=person,sequence=positions[jump_no] if index else 3-positions[jump_no],
                    name=person.name,unit=person.unit,code='bFdFdF' if jump_no==1 else 'bFF',
                    dd='5.1000' if jump_no==1 else '3.1500',ramp=str(jump_no),
                    status='已公布',outcome='已确认',score=score))
                if not a.scorecard_set.exists():
                    for seat in range(1,6):Scorecard.objects.create(attempt=a,seat=seat,values=['1','4','2'],operator=self.host)
                freeze(a,self.host)

        start=self.client.get(self.url,{'doc':f'start:{self.round.pk}'})
        self.assertEqual(start.status_code,200)
        start_text=''.join(p.extract_text() for p in PdfReader(BytesIO(start.content)).pages)
        self.assertEqual(start_text.count('两轮测试选手'),1)
        self.assertIn('预赛第1轮',start_text)
        self.assertIn('预赛第2轮',start_text)
        self.assertEqual(sum(line.startswith('预赛第2轮') for line in start_text.splitlines()),2)
        self.assertNotIn('跳次',start_text)
        from .report_center import start_table
        rows=start_table(self.round)['start_athletes']
        self.assertEqual([[r['sequence'] for r in person['rounds']] for person in rows],[[1,2],[2,1]])
        order=self.client.get(f'/?page=starts&tab=order&round={self.round.pk}')
        self.assertContains(order,'两轮测试选手',count=1)
        for sequence in (1,2):
            self.assertContains(order,f'<td class="rank" rowspan="2">{sequence}</td>',count=1)

        for mode,label,total in [('best','总分（取最佳）','133.62'),('sum','总分（相加）','230.22')]:
            with self.subTest(mode=mode):
                self.round.aggregation=mode
                self.round.save()
                freeze(a,self.host)
                response=self.client.get(self.url,{'doc':f'results:{self.round.pk}'})
                self.assertEqual(response.status_code,200)
                report=''.join(p.extract_text() for p in PdfReader(BytesIO(response.content)).pages)
                self.assertEqual(report.count('两轮测试选手'),1)
                for text in ('预赛 · 成绩公告','第一轮','第二轮','96.60',label,total,'J5','Tie\u3000破平值'):
                    self.assertIn(text,report)
                self.assertNotIn('预赛第',report)
                self.assertNotIn('判平值',report)

    def test_start_order_uses_current_compiled_rows_and_has_its_own_menu(self):
        Attempt.objects.create(round=self.round,sequence=2,bib='22',name='撤出选手',status='取消编排')
        from .report_center import document,render_document
        context=document(self.round,'start')
        self.assertEqual([row['bib'] for row in context['starts']],['21'])
        html=render_document(context,fmt='html')
        self.assertIn('出发顺序',html)
        self.assertNotIn('<th>跳次</th>',html)
        self.assertContains(self.client.get(f'/?page=start-orders&round={self.round.pk}'),f'data-report="start:{self.round.pk}"')
        self.assertNotContains(self.client.get(f'/?page=reports&round={self.round.pk}'),f'data-report="start:{self.round.pk}"')
        draw=self.client.get(f'/?page=starts&tab=draw&round={self.round.pk}')
        self.assertNotContains(draw,'打印出发顺序')
        order=self.client.get(f'/?page=starts&tab=order&round={self.round.pk}')
        self.assertContains(order,'DION Gabriel')
        self.assertNotContains(order,'撤出选手')

    def test_confirmation_and_bib_pdf_group_by_unit_and_share_roster_across_rounds(self):
        Registration.objects.create(event=self.event,discipline='AE',group=self.round.group,
                                    code='private-roster-id',name='未分配',unit='另一参赛队')
        for kind,page in [('confirm','athlete-confirmation'),('bib','bib-assignment')]:
            with self.subTest(kind=kind):
                menu=self.client.get(f'/?page={page}&round={self.final.pk}')
                self.assertContains(menu,f'data-report="{kind}:{self.round.pk}"',count=1)
                response=self.client.get(self.url,{'doc':f'{kind}:{self.round.pk}'})
                self.assertEqual(response.status_code,200)
                pages=[p.extract_text() for p in PdfReader(BytesIO(response.content)).pages]
                self.assertEqual(len(pages),2)
                self.assertIn('DION Gabriel',pages[0])
                self.assertIn('另一参赛队',pages[1])
                self.assertIn('待分配',pages[1])
                self.assertNotIn('private-roster-id',''.join(pages))
