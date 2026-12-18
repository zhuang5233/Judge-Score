from django.contrib.auth import get_user_model
from django.test import TestCase
from .models import Attempt, Declaration, Event, Meeting, Registration, Round


class ScheduleEditTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_superuser("scheduler"))
        self.event=Event.objects.create(meeting=Meeting.objects.create(title="冬季赛"),title="个人",kind="AE",
                                        date="2026-12-17",venue="雪场")
        self.url=f"/setup/event/{self.event.pk}/"
        self.pre=Round.objects.create(event=self.event,discipline="AE",group="男子",name="预赛",
                                      jumps=2,quota=6,next_phase="决赛",basis="规程")
        self.final=Round.objects.create(event=self.event,discipline="AE",group="男子",name="决赛",quota=0,basis="规程")
        self.entry=Registration.objects.create(event=self.event,discipline="AE",group="男子",name="张三",bib="12",code="A")
        self.data={"group_plan":'[["AE","男子"]]',"title":"个人","rules-INITIAL_FORMS":2,"rules-TOTAL_FORMS":2,
                   "revision":self.client.get(self.url).context["revision"]}
        for i,r in enumerate([self.pre,self.final]):
            for key in ("id","name","group","discipline","jumps","quota","next_phase","seats","basis","dd_table",
                        "short_policy","tie_policy","start_order","aggregation"):
                self.data[f"rules-{i}-{key}"]=getattr(r,key)

    def test_keep_declared_round(self):
        Declaration.objects.create(round=self.pre,registration=self.entry,jump=2,code="bFF",dd="3.150",ramp="1")
        self.data["rules-0-DELETE"]="on"
        self.assertContains(self.client.post(self.url,self.data),"已有动作申报")
        self.assertTrue(self.pre.declaration_set.exists())

    def test_keep_scored_jump(self):
        Attempt.objects.create(round=self.pre,jump=2,registration=self.entry,sequence=4,bib="12",name="张三",status="已确认",score=85)
        self.data["rules-0-jumps"]=1
        self.assertContains(self.client.post(self.url,self.data),"已有出场")
        self.pre.refresh_from_db()
        self.assertEqual(self.pre.jumps,2)

    def test_expand_jumps_preserves_draw(self):
        for jump in (1,2):
            Attempt.objects.create(round=self.pre,jump=jump,registration=self.entry,sequence=4,bib="12",name="张三")
        self.data["rules-0-jumps"]=3
        self.assertEqual(self.client.post(self.url,self.data).status_code,302)
        self.assertEqual(self.pre.attempt_set.get(jump=3).sequence,4)

    def test_quota_only_preserves_declarations_and_ids(self):
        decl=Declaration.objects.create(round=self.pre,registration=self.entry,jump=2,code="bFF",dd="3.150",ramp="1")
        self.data["rules-0-quota"]=8
        self.assertEqual(self.client.post(self.url,self.data).status_code,302)
        self.assertEqual(self.event.round_set.count(),2)
        self.assertEqual(self.event.round_set.get(pk=self.pre.pk).quota,8)
        self.assertEqual(self.pre.declaration_set.get(),decl)

    def change_age(self,age):
        self.data.update({"rules-0-group":"男子"+age,"rules-1-group":"男子"+age,
                          "group_plan":'[["AE","男子'+age+'"]]'})
        return self.client.post(self.url,self.data)

    def test_archived_group_edit_requires_reopening(self):
        from .setup import version
        meeting=self.event.meeting
        meeting.age_groups=["U14"]
        meeting.athletes={"A":{"age":"U14"}}
        meeting.save()
        self.event.archived=True
        self.event.save(update_fields=["archived"])
        self.data["revision"]=version(self.event)
        self.assertContains(self.change_age("U14"),"取消归档",status_code=409)
        self.assertEqual(self.event.round_set.filter(group="男子").count(),2)
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.group,"男子")
        page=self.client.get(self.url)
        self.assertContains(page,"取消归档并编辑")
        self.assertNotContains(page,'id="builder"')
        self.event.refresh_from_db()
        self.assertTrue(self.event.archived)
        result=self.client.post(f"/library/{self.event.pk}/archive/",{"mode":"open","source":"setup"})
        self.assertRedirects(result,self.url)
        self.data["revision"]=self.client.get(self.url).context["revision"]
        self.assertEqual(self.change_age("U14").status_code,302)
        self.assertEqual(self.event.round_set.filter(group="男子U14").count(),2)
        self.entry.refresh_from_db()
        self.assertEqual(self.entry.group,"男子U14")

    def test_no_age_to_named_and_back_with_entries(self):
        meeting=self.event.meeting
        meeting.age_groups=["U14"]
        meeting.athletes={"A":{"age":"U14"}}
        meeting.save()
        start=Attempt.objects.create(round=self.pre,registration=self.entry,sequence=1,bib="12",name="张三")
        decl=Declaration.objects.create(round=self.pre,registration=self.entry,jump=1,code="bFF",dd="3.150",ramp="1")
        for age in ("U14",""):
            self.data["revision"]=self.client.get(self.url).context["revision"]
            self.assertEqual(self.change_age(age).status_code,302)
            self.entry.refresh_from_db()
            self.assertEqual(self.entry.group,"男子"+age)
            self.assertEqual(self.event.round_set.filter(group=self.entry.group).count(),2)
            self.assertEqual(self.pre.attempt_set.get(),start)
            self.assertEqual(self.pre.declaration_set.get(),decl)

    def test_incompatible_age_preserves_original_group(self):
        meeting=self.event.meeting
        meeting.age_groups=["U14","U19"]
        meeting.athletes={"A":{"age":"U19"}}
        meeting.save()
        self.assertContains(self.change_age("U14"),"参赛名单与目标组别不符")
        self.assertEqual(self.event.round_set.filter(group="男子").count(),2)

    def test_stale_age_is_rejected(self):
        self.assertContains(self.change_age("已撤销"),"请选择本届已有组别")
        self.assertEqual(self.event.round_set.filter(group="男子").count(),2)

    def test_team_age_follows_roster_and_declaration_link(self):
        from uuid import uuid4
        from .models import TeamRoster, TeamDeclarationAccess
        self.event.kind="AET"
        self.event.save()
        meeting=self.event.meeting
        meeting.age_groups=["青年"]
        meeting.athletes={"A":{"age":"青年"}}
        meeting.save()
        scope=dict(event=self.event,discipline="AET",group="混合")
        self.event.round_set.update(**scope)
        user=get_user_model().objects.get(username="scheduler")
        roster=TeamRoster.objects.create(**scope,editor=user,members=[{"athlete":"A"}])
        link=TeamDeclarationAccess.objects.create(**scope,team="一队",token=uuid4(),operator=user)
        self.data.update({"revision":self.client.get(self.url).context["revision"],
                          "rules-0-group":"混合青年","rules-1-group":"混合青年",
                          "rules-0-discipline":"AET","rules-1-discipline":"AET",
                          "group_plan":'[["AET","混合青年"]]'})
        self.assertEqual(self.client.post(self.url,self.data).status_code,302)
        roster.refresh_from_db()
        self.assertEqual(roster.group,"混合青年")
        self.assertEqual(TeamDeclarationAccess.objects.get(token=link.token).group,"混合青年")

    def test_correct_age_only_after_publication_preserves_live_state(self):
        from .models import Bulletin
        meeting=self.event.meeting
        meeting.age_groups=["U19"]
        meeting.athletes={"A":{"age":"U19"}}
        meeting.save()
        self.pre.phase="开始"
        self.pre.save()
        bulletin=Bulletin.objects.create(round=self.pre,version=1,content={"group":"男子"},
                                         issuer=get_user_model().objects.get(username="scheduler"))
        self.data["revision"]=self.client.get(self.url).context["revision"]
        self.assertEqual(self.change_age("U19").status_code,302)
        self.pre.refresh_from_db()
        self.entry.refresh_from_db()
        bulletin.refresh_from_db()
        self.assertEqual((self.pre.group,self.entry.group,self.pre.phase,self.pre.paused),("男子U19","男子U19","开始",False))
        self.assertEqual(bulletin.content,{"group":"男子"})
        self.data["revision"]=self.client.get(self.url).context["revision"]
        self.data["rules-0-jumps"]=3
        self.assertContains(self.change_age(""),"已开赛")
