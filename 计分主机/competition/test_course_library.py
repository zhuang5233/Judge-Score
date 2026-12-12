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
