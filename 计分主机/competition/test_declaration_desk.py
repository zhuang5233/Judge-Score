from unittest.mock import patch
from decimal import Decimal
from django.contrib.auth.models import User
from django.test import TestCase,Client,override_settings
from .models import Meeting,Event,Registration,Round,Attempt,Declaration,TeamDeclarationAccess,StartList
from .declarations import sync_entry
from .difficulty import event_table


class DeclarationDeskTests(TestCase):
    def setUp(self):
        self.admin=User.objects.create_superuser("动作管理员")
        self.client.force_login(self.admin)
        meet=Meeting.objects.create(title="测试赛")
        self.event=Event.objects.create(title="女子个人",date="2026-12-05",meeting=meet,kind="AE")
        opts=dict(group="女子青年",event=self.event,discipline="AE",basis="测试",dd_table="fis20230623")
        self.first=Round.objects.create(phase="开始",**opts,name="预赛",jumps=2,quota=1,next_phase="决赛")
        self.final=Round.objects.create(phase="开始",**opts,name="决赛",quota=0)
        self.people=[]
        for i,unit in enumerate(["甲队","甲队","乙队"],1):
            r=Registration.objects.create(event=self.event,discipline="AE",group=self.first.group,unit=unit,
                                         name="选手"+str(i),code=str(i),bib=str(i),sex="女",status="已确认")
            sync_entry(r,self.admin)
            self.people.append(r)
        self.base=f"/round/{self.first.pk}/"
        self.client.post(self.base+"team-access/",dict(team="甲队"))
        self.portal="/team-declare/"+str(TeamDeclarationAccess.objects.get().token)+"/"

    def test_scope_multiple_devices_and_future_round(self):
        devices=[Client(),Client()]
        url=f"{self.portal}?round={self.final.pk}&jump=1"
        for c in devices:
            response=c.get(url)
            self.assertContains(response,"选手2")
            self.assertNotContains(response,"选手3")
        payload=dict(entry=self.people[0].pk,revision=0,table_revision=0,code="bFdFdF",ramp="2",
                     dd="9",dd_mode="manual",dd_category="M")
        self.assertEqual(devices[0].post(url,payload).status_code,302)
        self.assertEqual(devices[1].post(url,payload).status_code,409)
        self.assertEqual(devices[1].post(url,dict(payload,entry=self.people[2].pk)).status_code,404)
        self.assertEqual(devices[1].post(url,dict(payload,entry=self.people[1].pk)).status_code,302)
        d=Declaration.objects.get(registration=self.people[0])
        self.assertEqual((d.round_id,d.dd,d.dd_manual),(self.final.pk,Decimal("5.4060"),False))
        self.assertFalse(Attempt.objects.filter(round=self.final).exists())
        foreign=Round.objects.create(phase="开始",event=self.event,name="另组",group="男子青年",discipline="AE",quota=0,basis="测试")
        self.assertEqual(devices[0].get(self.portal+f"?round={foreign.pk}").status_code,404)
        self.client.post(self.base+"team-access/",dict(team="甲队",op="revoke"))
        self.assertEqual(devices[0].get(url).status_code,404)

    def test_dd_crud_and_scoring_snapshots(self):
        data=dict(entry=self.people[0].pk,revision=0,table_revision=0,code="bFdFdF",ramp="2")
        self.assertEqual(Client().post(self.portal,data).status_code,302)
        original=Attempt.objects.get(round=self.first,registration=self.people[0],jump=1)
        self.assertEqual(Client().post(self.portal+"?jump=2",data).status_code,302)
        historical=Attempt.objects.get(round=self.first,registration=self.people[0],jump=2)
        historical.status="已公布";historical.score=90;historical.save()
        self.assertEqual(self.client.post(self.base+"difficulty/",dict(revision=0,code="测试动作",M="4.1000",F="4.2000")).status_code,302)
        response=self.client.post(self.base+"difficulty/",dict(revision=1,original="bFdFdF",code="bFdFdF",M="5",F="6"))
        self.assertEqual(response.status_code,302)
        original.refresh_from_db();historical.refresh_from_db()
        self.assertEqual(original.dd,6)
        self.assertEqual((historical.dd,historical.score),(Decimal("5.4060"),90))
        self.assertEqual(self.client.post(self.base+"difficulty/",dict(revision=2,original="bFdFdF",op="delete")).status_code,302)
        self.event.refresh_from_db();original.refresh_from_db()
        self.assertNotIn("bFdFdF",event_table(self.event))
        self.assertTrue(original.dd_manual)
        other=Event.objects.create(title="其他场",date="2026-12-05")
        self.assertIn("bFdFdF",event_table(other))
        self.assertNotIn("测试动作",event_table(other))
        self.assertEqual(Client().post(self.portal,data).status_code,409)

    def test_draw_applies_all_jumps_and_redraw_replaces_live_order(self):
        def order(values): values.reverse()
        with patch("secrets.SystemRandom.shuffle",side_effect=order):
            for n in (0,1):
                resp=self.client.post(self.base+"draw/",dict(version=n,one_click=1),follow=True)
                self.assertContains(resp,f"出发单 v{n+1}")
                sheet=StartList.objects.get(round=self.first,version=n+1)
                for j in (1,2):
                    actual=list(Attempt.objects.filter(round=self.first,jump=j).order_by("sequence").values_list("bib",flat=True))
                    self.assertEqual(actual,sheet.content["draw"]["order"])
        self.assertEqual(StartList.objects.count(),2)
        self.assertFalse(Attempt.objects.filter(round=self.final).exists())
        self.assertEqual(self.client.post(f"/round/{self.final.pk}/draw/",dict(version=0)).status_code,400)

    @override_settings(ROOT_URLCONF="team_urls")
    def test_portal_listener_exposes_only_team_form(self):
        self.assertContains(self.client.get(self.portal),"甲队")
        self.assertEqual(self.client.get("/host/").status_code,404)
        self.assertEqual(self.client.get("/?page=desk").status_code,404)
