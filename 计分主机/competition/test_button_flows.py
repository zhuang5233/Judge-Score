from django.contrib.auth.models import User
from django.test import TestCase

from .models import Attempt, Bulletin, Event, Meeting, Round, Scorecard


class ButtonFlows(TestCase):
    def setUp(self):
        self.admin=User.objects.create_superuser("flow-admin")
        self.client.force_login(self.admin)
        self.m=Meeting.objects.create(title="目标赛事")
        self.e=Event.objects.create(meeting=self.m,title="男子个人",kind="AE",date="2026-12-17")
        self.r=Round.objects.create(event=self.e,group="男子U14",name="决赛",discipline="AE",quota=0,basis="规程")
        self.a,self.b=[Attempt.objects.create(round=self.r,sequence=i,bib=str(i),name=f"选手{i}",code="bFF",dd=3,ramp="1") for i in (1,2)]
        self.start=f"/round/{self.r.pk}/control/"
        self.desk=f"/?round={self.r.pk}"
        self.assertEqual(self.client.post(self.start,{"op":"start"}).status_code,302)

    def action(self,a,op,**data):
        return self.client.post(f"/attempt/{a.pk}/",dict(op=op,**data))

    def publish_first(self):
        for n in range(1,6):
            Scorecard.objects.create(attempt=self.a,seat=n,values=["1","4","2"],operator=self.admin)
        self.assertEqual(self.action(self.b,"activate").status_code,302)

    def test_final_dnf_is_ranked_after_scores(self):
        from .ranking import eligible_for_advance
        self.publish_first()
        self.assertEqual(self.action(self.b,"DNF").status_code,302)
        self.assertEqual(self.action(self.b,"finish").status_code,302)
        standings=Bulletin.objects.latest("version").content["standings"]
        self.assertEqual([(v["bib"],v["rank"]) for v in standings],[("1",1),("2",2)])
        self.assertEqual((standings[1]["score"],standings[1]["formula_rank"]),("",2))
        self.assertEqual([v["bib"] for v in eligible_for_advance(standings,self.r)],["1"])
        self.assertContains(self.client.get(self.desk+"&page=rank"),"<td>DNF</td>")
        self.assertEqual(self.action(self.b,"correct_status",outcome="DSQ").status_code,302)
        self.assertIsNone(Bulletin.objects.latest("version").content["standings"][1]["rank"])

    def test_dnf_only_ranks_in_finals_without_a_valid_total(self):
        from .ranking import ranking
        def result(bib,outcome,score="",jump=1):
            return dict(bib=bib,name=bib,score=score,outcome=outcome,jump=jump,cards=[])
        rows=[result("1","DNS"),result("2","DNF"),result("3","DSQ"),result("4","DNF"),
              result("5","已确认","0"),result("6","已确认","0")]
        self.r.name="预赛第1轮"
        self.assertFalse(any(x["rank"] for x in ranking(rows[:4],self.r)))
        self.r.name="决赛第1轮"
        self.r.result_overrides={"5":{"score":"2.00"}}
        self.assertEqual([(v["bib"],v["rank"]) for v in ranking(rows,self.r)],
                         [("5",1),("6",2),("2",3),("4",3),("1",None),("3",None)])
        self.r.result_overrides={}
        self.assertEqual([v["rank"] for v in ranking(rows,self.r)],[1,1,3,3,None,None])
        self.r.jumps=2
        rows.append(result("2","已确认","50",2))
        self.assertEqual(ranking(rows,self.r)[0]["bib"],"2")

    def test_status_correction_replaces_published_result_and_keeps_next_active(self):
        self.publish_first()
        original=Bulletin.objects.get(round=self.r)
        self.assertEqual(self.action(self.a,"correct_status",outcome="DSQ").status_code,302)
        self.a.refresh_from_db()
        self.assertEqual((self.a.status,self.a.outcome,self.a.score),("已公布","DSQ",None))
        updated=Bulletin.objects.get(round=self.r,version=original.version+1)
        self.assertEqual(updated.content["rows"][0]["outcome"],"DSQ")
        self.assertEqual(updated.content["rows"][0]["score"],"")
        self.assertContains(self.client.get(self.desk+f"&inspect={self.a.pk}"),"恢复正常完赛")
        self.assertEqual(self.action(self.a,"correct_status",outcome="正常完赛").status_code,302)
        self.b.refresh_from_db()
        self.assertEqual(self.b.status,"收分中")
        self.assertEqual(Bulletin.objects.latest("version").content["rows"][0]["score"],original.content["rows"][0]["score"])

    def test_reopen_last_exception_resumes_scoring_without_another_start(self):
        self.publish_first()
        self.assertEqual(self.action(self.b,"DNS").status_code,302)
        self.assertEqual(self.action(self.b,"reopen").status_code,302)
        self.r.refresh_from_db()
        self.assertEqual(self.r.phase,"开始")
        self.assertEqual(self.action(self.b,"card",seat=1,values="1 4 2").status_code,302)
        self.assertEqual(Bulletin.objects.count(),1)

    def test_stale_pause_cannot_pause_the_next_athlete(self):
        self.publish_first()
        self.assertEqual(self.action(self.a,"pause").status_code,409)
        self.r.refresh_from_db()
        self.assertFalse(self.r.paused)
        self.assertEqual(self.action(self.b,"pause").status_code,302)
        self.assertEqual(self.action(self.b,"resume").status_code,302)

    def test_incomplete_stage_command_does_not_silently_prepare(self):
        self.assertEqual(self.client.post(self.start,{}).status_code,400)
        self.r.refresh_from_db()
        self.assertEqual(self.r.phase,"开始")

    def test_unknown_archive_mode_cannot_reopen(self):
        self.client.post(self.start,{"op":"prepare"})
        self.a.status="就绪"
        self.a.save(update_fields=["status"])
        url=f"/library/{self.e.pk}/archive/"
        self.assertEqual(self.client.post(url,{"mode":"archive"}).status_code,302)
        self.assertEqual(self.client.post(url,{}).status_code,400)
        self.e.refresh_from_db()
        self.assertTrue(self.e.archived)

    def test_lineup_cannot_drop_received_cards(self):
        Scorecard.objects.create(attempt=self.a,seat=1,values=["1","4","2"],operator=self.admin)
        url=f"/round/{self.r.pk}/lineup/"
        revision=self.client.get(url).context["revision"]
        self.assertEqual(self.client.post(url,{"revision":revision,"order":"2"}).status_code,409)
        self.assertEqual(Attempt.objects.get(status="收分中"),self.a)
        self.assertEqual(self.a.scorecard_set.count(),1)
        self.assertEqual(self.client.post(url,{"revision":revision,"order":"1"}).status_code,302)

    def test_meeting_navigation_keeps_round(self):
        for url in (f"/meet/{self.m.pk}/",f"/meet/{self.m.pk}/pool/"):
            html=self.client.get(url).content.decode().split("</nav>")[0]
            for page in ("desk","rank","reports","devices"):
                self.assertIn(f"?page={page}&amp;round={self.r.pk}",html)

    def test_home_prefers_live_round_over_newer_unstarted_meeting(self):
        other=Meeting.objects.create(title="下周赛事")
        event=Event.objects.create(meeting=other,title="新赛",kind="AE",date="2027-01-17")
        upcoming=Round.objects.create(event=event,group="女子U19",name="决赛",discipline="AE",quota=0,basis="规程")
        self.assertEqual(self.client.get("/").context["selection"],self.r)
        self.assertEqual(self.client.get(f"/?round={upcoming.pk}").context["selection"],upcoming)

    def change_rank(self,**data):
        latest=Bulletin.objects.filter(round=self.r).latest("version")
        return self.client.post(f"/round/{self.r.pk}/standings/",dict(bib="1",version=latest.version,**data))

    def test_rank_only_change_keeps_corrected_total_until_explicit_restore(self):
        self.publish_first()
        self.assertEqual(self.change_rank(score="88.50").status_code,302)
        self.assertEqual(self.change_rank(rank="1",score="").status_code,302)
        self.r.refresh_from_db()
        self.assertEqual(self.r.result_overrides["1"],{"score":"88.50","rank":1})
        self.assertEqual(self.change_rank(rank="",score="").status_code,400)
        self.assertEqual(self.change_rank(op="restore").status_code,302)
        self.r.refresh_from_db()
        self.assertEqual(self.r.result_overrides,{})

    def test_disqualification_cannot_leave_previous_override_in_ranking(self):
        self.publish_first()
        self.assertEqual(self.change_rank(score="88.50",rank="1").status_code,302)
        self.assertEqual(self.action(self.a,"correct_status",outcome="DSQ").status_code,302)
        row=Bulletin.objects.latest("version").content["standings"][0]
        self.assertEqual((row["rank"],row["score"]),(None,""))

    def test_prepared_round_rejects_stale_exception_button(self):
        self.assertEqual(self.client.post(self.start,{"op":"prepare"}).status_code,302)
        self.assertEqual(self.action(self.a,"DNS").status_code,409)
        self.a.refresh_from_db()
        self.assertEqual(self.a.status,"收分中")

    def test_archived_ranking_cannot_republish(self):
        self.publish_first()
        self.action(self.b,"DNS")
        self.action(self.b,"finish")
        self.assertEqual(self.client.post(f"/library/{self.e.pk}/archive/",{"mode":"archive"}).status_code,302)
        self.assertEqual(self.change_rank(score="88.50").status_code,409)

    def test_advance_uses_only_version_seen_by_operator(self):
        self.r.all_advance=True
        self.r.save(update_fields=["all_advance"])
        target=Round.objects.create(event=self.e,group=self.r.group,name="下一轮",discipline="AE",quota=0,basis="规程")
        self.publish_first()
        self.assertEqual(self.action(self.b,"DNS").status_code,302)
        self.assertEqual(self.action(self.b,"finish").status_code,302)
        old=Bulletin.objects.latest("version")
        self.assertEqual(self.change_rank(score="88.50").status_code,302)
        url=f"/round/{self.r.pk}/advance/"
        self.assertEqual(self.client.post(url,dict(target=target.pk,version=old.version)).status_code,409)
        self.assertFalse(Attempt.objects.filter(round=target).exists())
        current=Bulletin.objects.latest("version")
        self.assertEqual(self.client.post(url,dict(target=target.pk,version=current.version)).status_code,302)
        self.assertEqual(Attempt.objects.get(round=target).bib,"1")

    def test_last_unpublished_exception_needs_finish_before_advance(self):
        self.r.all_advance=True
        self.r.save(update_fields=["all_advance"])
        Round.objects.create(event=self.e,group=self.r.group,name="下一轮",discipline="AE",quota=0,basis="规程")
        self.publish_first()
        self.assertEqual(self.action(self.b,"DNS").status_code,302)
        page=self.client.get(self.desk)
        self.assertContains(page,">结束本轮</button>")
        self.assertNotContains(page,">晋级</a>")
        self.assertNotContains(self.client.get(self.desk+"&page=rank"),'class="rankAdvance"')
        self.assertEqual(self.action(self.b,"finish").status_code,302)
        self.assertContains(self.client.get(self.desk),">晋级</a>")
        self.assertContains(self.client.get(self.desk+"&page=rank"),'class="rankAdvance"')

    def test_reselecting_finished_round_cannot_reopen_published_cards(self):
        self.publish_first()
        self.assertEqual(self.action(self.b,"DNS").status_code,302)
        self.assertEqual(self.action(self.b,"finish").status_code,302)
        self.assertEqual(self.client.post(self.start,{"op":"prepare"}).status_code,302)
        page=self.client.get(self.desk)
        self.assertIsNone(page.context["active"])
        self.assertNotContains(page,'value="finish"')

    def test_preparing_again_finds_unpublished_last_dns(self):
        self.publish_first()
        self.assertEqual(self.action(self.b,"DNS").status_code,302)
        self.assertEqual(self.client.post(self.start,{"op":"prepare"}).status_code,302)
        self.assertEqual(self.client.get(self.desk).context["active"],self.b)

    def test_restart_keeps_unpublished_dns_until_next_athlete(self):
        self.assertEqual(self.action(self.a,"DNS").status_code,302)
        for op in ("prepare","start"):
            self.assertEqual(self.client.post(self.start,{"op":op}).status_code,302)
        self.assertEqual(self.client.get(self.desk).context["active"],self.a)
        self.assertEqual(self.action(self.b,"activate").status_code,302)
        self.assertEqual(Bulletin.objects.get().content["rows"][0]["outcome"],"DNS")

    def test_open_in_library_follows_live_stage_of_selected_competition(self):
        target=Round.objects.create(event=self.e,group="女子U14",name="第二轮",discipline="AE",quota=0,basis="规程")
        self.assertEqual(self.client.post(f"/round/{target.pk}/control/",{"op":"prepare"}).status_code,302)
        page=self.client.get("/?page=library")
        self.assertEqual(page.context["library_groups"][0]["events"][0].entry_round,target)

    def test_previously_published_legacy_correction_still_allows_advance(self):
        self.r.all_advance=True
        self.r.save(update_fields=["all_advance"])
        target=Round.objects.create(event=self.e,group=self.r.group,name="第二轮",discipline="AE",quota=0,basis="规程")
        self.publish_first()
        self.action(self.b,"DNS")
        self.action(self.b,"finish")
        Attempt.objects.filter(pk=self.a.pk).update(status="已确认")
        self.assertContains(self.client.get(self.desk+"&page=rank"),'class="rankAdvance"')
        edition=Bulletin.objects.latest("version")
        response=self.client.post(f"/round/{self.r.pk}/advance/",dict(target=target.pk,version=edition.version))
        self.assertEqual(response.status_code,302)
        self.assertEqual(Attempt.objects.get(round=target).bib,"1")
