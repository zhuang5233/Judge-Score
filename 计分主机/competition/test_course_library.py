from decimal import Decimal
from django.contrib.auth.models import User
from django.test import TestCase
from .models import (Meeting,Event,Round,VenueMeasure,Attempt,Registration,Scorecard,Record,Bulletin,
                     Advancement,StartList,ReportBook,RuleEdition,Official,Device,Declaration,DeclarationChange,SeatReview,TeamRoster,TeamDeclarationAccess)


class CourseLibraryTests(TestCase):
    def setUp(self):
        self.admin=User.objects.create_superuser('course-host')
        self.client.force_login(self.admin)
        self.meet=Meeting.objects.create(title='冬季赛',details=dict(date='2026-12-06',end_date='2026-12-08',venue='原场地'),course=[dict(section='助滑道',length='65',height=None,slope='26')])
        self.event=Event.objects.create(meeting=self.meet,title='个人赛',kind='AE',**self.meet.details)
        self.other=Event.objects.create(meeting=self.meet,title='双人赛',kind='AES',**self.meet.details)
        self.round=Round.objects.create(event=self.event,discipline='AE',group='男子',name='预赛',quota=0,basis='规程')

    def course_data(self):
        return dict(op='save',revision=self.meet.revision,title=self.meet.title,venue='新场地',date='2026-12-06',end_date='2026-12-08',
                    inrun_length='65',inrun_slope='26',table_length='21',landing_length='30',landing_slope='34',
                    **{'kickers-TOTAL_FORMS':'2','kickers-INITIAL_FORMS':'0','kickers-0-section':'1','kickers-0-length':'4','kickers-0-height':'2','kickers-0-slope':'56',
                       'kickers-1-section':'2','kickers-1-length':'6.7','kickers-1-height':'3.5','kickers-1-slope':'65'})

    def test_gss_course_fields_save_to_both_independent_competitions(self):
        response=self.client.post(f'/meet/{self.meet.pk}/',self.course_data())
        self.assertEqual(response.status_code,302,response.content)
        self.meet.refresh_from_db()
        self.assertEqual([v['section'] for v in self.meet.course],['助滑道','平台','着陆坡','跳台1','跳台2'])
        for event in (self.event,self.other):
            self.assertEqual(event.venuemeasure_set.get(section='跳台2').length,Decimal('6.7'))
            self.assertEqual(event.venuemeasure_set.get(section='着陆坡').slope,Decimal('34'))

    def test_invalid_measurement_does_not_overwrite_shared_course(self):
        before=self.meet.course
        data=self.course_data();data['kickers-0-height']='not-number'
        response=self.client.post(f'/meet/{self.meet.pk}/',data)
        self.assertEqual(response.status_code,200)
        self.meet.refresh_from_db();self.assertEqual(self.meet.course,before)
        self.assertContains(response,'not-number')

    def test_duplicate_kicker_numbers_do_not_overwrite_course(self):
        data=self.course_data();data['kickers-1-section']='跳台1'
        self.assertEqual(self.client.post(f'/meet/{self.meet.pk}/',data).status_code,200)
        self.meet.refresh_from_db();self.assertEqual(len(self.meet.course),1)

    def fill_results(self):
        person=Registration.objects.create(event=self.event,discipline='AE',group='男子',code='A',name='甲',unit='甲队',bib='1')
        a=Attempt.objects.create(round=self.round,registration=person,sequence=1,bib='1',name='甲',unit='甲队',code='bFF',dd=3,ramp='1',status='已公布',score=63)
        old=Attempt.all_attempts.create(round=self.round,sequence=1,bib='1',name='甲',code='bFF',dd=3,ramp='1',status='重跳作废')
        a.replaces=old;a.save()
        Scorecard.objects.create(attempt=a,seat=1,values=['1','4','2'],operator=self.admin)
        Record.objects.create(attempt=a,operator=self.admin,note='测试')
        SeatReview.objects.create(attempt=a,seat=1,reason='旧记录',opened_by=self.admin)
        b=Bulletin.objects.create(round=self.round,version=1,content={},issuer=self.admin)
        final=Round.objects.create(event=self.event,discipline='AE',group='男子',name='决赛',quota=0,basis='规程')
        Advancement.objects.create(source=self.round,target=final,bulletin=b,operator=self.admin,basis='规程')
        StartList.objects.create(round=self.round,version=1,content={},issuer=self.admin)
        ReportBook.objects.create(event=self.event,version=1,manifest={},issuer=self.admin,sha256='0'*64,payload=b'pdf')
        RuleEdition.objects.create(event=self.event,version=1,rules=[],editor=self.admin)
        official=Official.objects.create(event=self.event,category='评分裁判',position='J1',name='裁判',unit='中国')
        account=User.objects.create_user('deletable-seat',is_staff=True)
        Device.objects.create(event=self.event,position='J1',account=account,official=official,entry_seed='test',paired=True)
        d=Declaration.objects.create(registration=person,round=self.round,jump=1,code='bFF',dd=3,ramp='1')
        DeclarationChange.objects.create(declaration=d,operator=self.admin,after={})
        TeamRoster.objects.create(event=self.event,discipline='AET',group='混团',members=[],editor=self.admin)
        self.meet.live_round=self.round.pk;self.meet.save()
        return account

    def test_delete_preview_is_read_only_and_confirmation_is_required(self):
        self.fill_results()
        url=f'/library/{self.event.pk}/delete/'
        self.assertContains(self.client.get(url),'个人赛')
        self.assertTrue(Event.objects.filter(pk=self.event.pk).exists())
        self.assertEqual(self.client.post(url).status_code,400)
        self.assertTrue(Scorecard.objects.exists())

    def test_admin_can_delete_archived_competition_and_its_associations_only(self):
        account=self.fill_results()
        Event.objects.filter(pk=self.event.pk).update(archived=True)
        response=self.client.post(f'/library/{self.event.pk}/delete/',{'confirm':'delete'})
        self.assertEqual(response.status_code,302,response.content)
        self.assertFalse(Event.objects.filter(pk=self.event.pk).exists())
        self.assertTrue(Event.objects.filter(pk=self.other.pk).exists())
        for model in (Attempt.all_attempts,Scorecard.objects,Bulletin.objects,ReportBook.objects,Declaration.objects,RuleEdition.objects,Advancement.objects,Device.objects):self.assertFalse(model.exists())
        account.refresh_from_db();self.assertFalse(account.is_active)
        self.meet.refresh_from_db();self.assertIsNone(self.meet.live_round)

    def test_whole_meeting_delete_and_staff_permissions(self):
        self.fill_results()
        url=f'/meet/{self.meet.pk}/delete/'
        staff=User.objects.create_user('non-admin',is_staff=True)
        self.client.force_login(staff)
        self.assertEqual(self.client.get(url).status_code,403)
        self.assertEqual(self.client.post(url,{'confirm':'delete'}).status_code,403)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.post(url,{'confirm':'delete'}).status_code,302)
        self.assertFalse(Meeting.objects.filter(pk=self.meet.pk).exists())
        self.assertFalse(Event.objects.exists())

    def test_live_scoring_must_be_paused_before_deleting(self):
        Attempt.objects.create(round=self.round,sequence=1,bib='1',name='甲',code='bFF',dd=3,ramp='1',status='收分中')
        url=f'/library/{self.event.pk}/delete/'
        self.assertEqual(self.client.post(url,{'confirm':'delete'}).status_code,409)
        self.round.paused=True;self.round.save()
        self.assertEqual(self.client.post(url,{'confirm':'delete'}).status_code,302)

    def test_old_custom_course_sections_are_preserved_in_the_edit_form(self):
        self.meet.course.append(dict(section='自定义区段',length='12',height='1',slope='6'))
        self.meet.save()
        data=self.course_data();data.update({'kickers-TOTAL_FORMS':'3','kickers-2-section':'自定义区段','kickers-2-length':'12','kickers-2-height':'1','kickers-2-slope':'6'})
        self.assertContains(self.client.get(f'/meet/{self.meet.pk}/'),'自定义区段')
        self.assertEqual(self.client.post(f'/meet/{self.meet.pk}/',data).status_code,302)
        self.meet.refresh_from_db()
        self.assertEqual(next(v for v in self.meet.course if v['section']=='自定义区段')['length'],'12')

    def test_shared_course_can_be_saved_when_a_sibling_is_archived(self):
        VenueMeasure.objects.create(event=self.other,section='助滑道',length=60)
        Event.objects.filter(pk=self.other.pk).update(archived=True)
        self.assertEqual(self.client.post(f'/meet/{self.meet.pk}/',self.course_data()).status_code,302)
        self.other.refresh_from_db();self.assertTrue(self.other.archived)
        self.assertEqual(self.other.venuemeasure_set.get(section='助滑道').length,Decimal('65'))

    def test_cross_competition_qualification_is_not_silently_deleted(self):
        b=Bulletin.objects.create(round=self.round,version=1,content={},issuer=self.admin)
        r=Round.objects.create(event=self.other,discipline='AE',group='男子',name='决赛',quota=0,basis='规程')
        Advancement.objects.create(source=self.round,target=r,bulletin=b,operator=self.admin,basis='外部关联')
        self.assertEqual(self.client.post(f'/library/{self.event.pk}/delete/',{'confirm':'delete'}).status_code,409)
        self.assertTrue(Event.objects.filter(pk=self.event.pk).exists())
        self.assertTrue(Advancement.objects.exists())

    def test_meeting_staff_is_shared_with_new_competitions_and_rule_copies(self):
        from .report_center import metadata

        post = dict(self.course_data(), **{"people-TOTAL_FORMS": "3", "people-INITIAL_FORMS": "0"})
        people = [
            ("仲裁委员会", "仲裁主任", "周宁"),
            ("赛事官员", "裁判长", "宋明"),
            ("评分裁判", "J1", "李青"),
        ]
        for index, (category, position, name) in enumerate(people):
            for key, value in dict(category=category, position=position, name=name, unit="赛事组委会").items():
                post[f"people-{index}-{key}"] = value
        self.assertEqual(self.client.post(f"/meet/{self.meet.pk}/", post).status_code, 302)
        self.meet.refresh_from_db()
        self.assertEqual(len(self.meet.officials), 3)
        self.assertEqual({p.name for p in self.event.official_set.all()}, {p[2] for p in people})
        self.assertEqual({p["name"] for p in metadata(self.round)["officials"]}, {"周宁","宋明"})
        self.assertEqual(self.meet.officials[2]["position"],"评分裁判")
        self.round.roundofficial_set.create(official=self.event.official_set.get(name="李青"),role="J2")
        self.assertEqual(metadata(self.round)["officials"][0]["position"],"J2")
        setup = self.client.get(f"/setup/event/{self.event.pk}/")
        self.assertContains(setup, "比赛名称")
        self.assertNotContains(setup, 'name="venue"')
        self.assertNotContains(setup, "李青")
        self.assertContains(self.client.get("/", dict(page="devices", round=self.round.pk)), "李青")

        source = Event.objects.create(kind="AE", title="规则来源", date="2026-12-06")
        original = Round.objects.create(event=source, discipline="AE", group="男子", name="决赛", quota=0, phase="完赛")
        unshared = Official.objects.create(event=source, category="评分裁判", position="J1", name="外场裁判", unit="其他赛事")
        original.roundofficial_set.create(official=unshared)
        result = self.client.post(f"/meet/{self.meet.pk}/", dict(
            revision=self.meet.revision, op="add", kind="AE", format="each", name="复制规则新比赛", copy=source.pk,
        ))
        self.assertEqual(result.status_code, 302)
        created = Event.objects.get(title="复制规则新比赛")
        self.assertEqual(set(created.official_set.values_list("name", flat=True)), {p[2] for p in people})
        self.assertEqual(created.round_set.get().phase, "准备")

    def test_legacy_panel_updates_person_in_place_and_restores_legacy_archive(self):
        from .library import restore_one, snapshot

        old = Official.objects.create(event=self.event, category="评分裁判", position="J1", name="原裁判", unit="队伍")
        other = Official.objects.create(event=self.other, category="评分裁判", position="J1", name="另场裁判", unit="队伍")
        link = self.round.roundofficial_set.create(official=old)
        response = self.client.get(f"/meet/{self.meet.pk}/")
        self.assertContains(response, "原裁判")
        self.assertContains(response, "另场裁判")
        forms = list(response.context["staff"].initial)
        data = dict(self.course_data(), **{"people-TOTAL_FORMS": "2", "people-INITIAL_FORMS": "2"})
        for index, person in enumerate(forms):
            for key, value in person.items():
                data[f"people-{index}-{key}"] = "更正姓名" if key == "name" and value == old.name else value
        invalid = dict(data, **{"people-TOTAL_FORMS": "0"})
        error = self.client.post(f"/meet/{self.meet.pk}/", invalid)
        self.assertContains(error, "人员清单已更新")
        self.assertEqual(self.client.post(f"/meet/{self.meet.pk}/", data).status_code, 302)
        old.refresh_from_db()
        other.refresh_from_db()
        link.refresh_from_db()
        self.assertEqual(link.official_id, old.pk)
        self.assertEqual(old.name, "更正姓名")
        self.assertEqual(other.name, "另场裁判")

        tables = snapshot(self.event)
        tables["meeting"][0].pop("officials")
        restored = restore_one(tables)
        restored_meet = Meeting.objects.exclude(pk=self.meet.pk).get()
        self.assertIsNone(restored_meet.officials)
        self.assertContains(self.client.get(f"/meet/{restored_meet.pk}/"), "更正姓名")

    def test_judge_needs_no_position_but_official_requires_a_job(self):
        url=f"/meet/{self.meet.pk}/?tab=staff"
        data=dict(self.course_data(),**{"people-TOTAL_FORMS":"1","people-INITIAL_FORMS":"0",
            "people-0-category":"赛事官员","people-0-name":"裁判甲","people-0-unit":"甲队"})
        self.assertEqual(self.client.post(url,data).status_code,200)
        data["people-0-category"]="评分裁判"
        self.assertEqual(self.client.post(url,data).status_code,302)
        self.meet.refresh_from_db()
        self.assertEqual(self.meet.officials[0]["position"],"评分裁判")
        self.assertNotContains(self.client.get(url),"职务／席位")

    def test_missing_staff_are_available_on_older_items_and_seats_independent(self):
        from .report_center import metadata
        self.meet.officials=[dict(category="评分裁判",position=str(i),name=f"选派{i}",unit="甲队") for i in range(1,6)]
        self.meet.officials.append(dict(category="赛事官员",position="技术代表",name="代表",unit="乙队"))
        self.meet.save()
        prior=Official.objects.create(event=self.event,**self.meet.officials[0])
        self.round.roundofficial_set.create(official=prior)
        other=Round.objects.create(event=self.other,discipline="AES",group="女子",name="决赛",quota=0)
        sibling=Round.objects.create(event=self.event,discipline="AE",group="男子",name="决赛",quota=0)
        def view(r):
            res=self.client.get(f"/round/{r.pk}/allocation/?tab=panel")
            return {role:(current,choices) for role,current,choices in res.context["roles"]}
        for r in (self.round,other):
            panel=view(r)
            self.assertEqual(len(panel["J1"][1]),5)
            self.assertEqual([p.name for p in panel["技术代表"][1]],["代表"])
        self.assertFalse(self.other.official_set.exists())
        self.assertEqual(str(view(self.round)["J1"][0]),str(prior.pk))
        def save(r,**values):
            self.meet.refresh_from_db()
            return self.client.post(f"/meet/{self.meet.pk}/pool/",dict(stage=r.pk,op="panel",revision=self.meet.revision,**values))
        choice=view(other)["J1"][1][0].choice_id
        self.assertEqual(save(other,J1=choice,J2=choice).status_code,400)
        self.assertEqual(save(other,J3=choice).status_code,302)
        self.meet.refresh_from_db()
        self.assertIsNone(self.meet.athletes)
        self.assertIsNone(self.meet.age_groups)
        self.assertEqual(save(self.round,J2=prior.pk).status_code,302)
        for stage,seat in [(self.round,"J2"),(sibling,"J2"),(other,"J3")]:
            self.assertEqual([(p["position"],p["name"]) for p in metadata(stage)["officials"]],[(seat,"选派1")])
            self.assertEqual(self.client.get("/",dict(page="devices",round=stage.pk)).context["officials"][0].position,seat)
        self.assertEqual(save(other,source=self.round.pk).status_code,302)
        self.assertEqual(metadata(other)["officials"][0]["position"],"J2")

    def test_legacy_judge_keeps_assigned_seat_on_directory_edit(self):
        judge=Official.objects.create(event=self.event,category="评分裁判",position="3",name="甲",unit="甲队")
        link=self.round.roundofficial_set.create(official=judge)
        data=dict(self.course_data(),**{"people-TOTAL_FORMS":"1","people-INITIAL_FORMS":"1",
            "people-0-category":"评分裁判","people-0-name":"甲改","people-0-unit":"甲队"})
        self.assertEqual(self.client.post(f"/meet/{self.meet.pk}/?tab=staff",data).status_code,302)
        link.refresh_from_db()
        self.assertEqual((link.role,link.official.name),("J3","甲改"))
        self.assertEqual(self.other.official_set.get().name,"甲改")

    def test_devices_follow_event_panel_without_reassigning_the_judge(self):
        from django.test import Client
        judge=Official.objects.create(event=self.event,category="评分裁判",position="评分裁判",name="甲",unit="甲队")
        other=Official.objects.create(event=self.event,category="评分裁判",position="评分裁判",name="乙",unit="乙队")
        issue=f"/event/{self.event.pk}/issue/"
        payload=dict(position="J1",association=1,round=self.round.pk)
        self.assertEqual(self.client.post(issue,dict(payload,official=judge.pk)).status_code,400)
        self.round.roundofficial_set.create(official=judge,role="J1")
        self.assertEqual(self.client.post(issue,payload).status_code,302)
        terminal=Device.objects.get(position="J1").account
        client=Client()
        client.force_login(terminal)
        self.assertContains(client.get("/",dict(round=self.round.pk)),"J1 · 甲")
        second=Round.objects.create(event=self.event,discipline="AE",group="女子",name="决赛",quota=0)
        self.assertContains(client.get("/",dict(round=second.pk)),"J1 · 未选派")
        second.roundofficial_set.create(official=other,role="J1")
        self.assertContains(client.get("/",dict(round=second.pk)),"J1 · 乙")
        self.assertEqual(self.client.post(issue,dict(payload,official=other.pk)).status_code,400)
        self.assertEqual(self.client.post(issue,dict(payload,round=second.pk)).status_code,302)
        self.assertEqual(Device.objects.get(position="J1").account_id,terminal.pk)
