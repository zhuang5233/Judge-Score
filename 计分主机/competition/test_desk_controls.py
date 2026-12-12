from django.test import TestCase
from django.contrib.auth.models import User
from .models import Event, Round, Attempt, Scorecard, Meeting


class DeskControls(TestCase):
    def setUp(self):
        self.admin=User.objects.create_superuser("desk-admin")
        self.client.force_login(self.admin)
        event=Event.objects.create(title="主控布局",date="2026-12-06")
        self.round=Round.objects.create(event=event,name="预赛",group="男子",discipline="AE",phase="开始",quota=1,basis="规程")
        self.current=Attempt.objects.create(round=self.round,sequence=1,bib="01",name="当前选手",code="bFF",dd=3,ramp="1",status="收分中")
        self.next=Attempt.objects.create(round=self.round,sequence=2,bib="02",name="待赛选手",code="bFF",dd=3,ramp="2")

    def test_queue_and_scoring_share_one_console_and_one_subject_header(self):
        Scorecard.objects.create(attempt=self.current,seat=1,values=["1.5","4.2","2.3"],operator=self.admin)
        response=self.client.get(f"/?round={self.round.pk}")
        self.assertContains(response,'class="card competitionConsole"',count=1)
        self.assertContains(response,'class="controlSubject"',count=1)
        self.assertNotContains(response,'class="scoreSubject"')
        self.assertNotContains(response,">本跳控制</h2>")
        self.assertNotContains(response,">实时分数</h2>")
        self.assertNotContains(response,"分项明细与纸单补录")
        self.assertNotContains(response,"竞赛操作")
        self.assertNotContains(response,"下一出场")
        self.assertContains(response,'class="deskScoreInput"',count=15)
        self.assertContains(response,'value="1.5"')
        self.assertContains(response,'data-inspect="'+str(self.next.pk)+'"')
        self.assertContains(response,">下一跳</button>")
        self.assertNotContains(response,"公布并选择下一位")
        html=response.content.decode()
        queue=html.split('<nav class="deskQueue"',1)[1].split('<section class="consoleWork attemptControl"',1)[0]
        self.assertNotIn("<form",queue)
        self.assertNotIn("修改申报",queue)
        self.assertIn('data-inspect="'+str(self.next.pk)+'"',queue)
        self.assertNotIn(">操作</a>",queue)
        self.assertNotIn("选中",queue)
        self.assertNotIn('class="queueState"',queue)
        self.assertNotIn('class="queueDeclaration"',queue)
        self.assertNotIn("第 1 跳",queue)
        self.assertIn('data-attempt="'+str(self.current.pk)+'"',queue)
        self.assertIn('class="queueMain"',queue)
        self.assertIn('class="queueReplay"',queue)
        self.assertNotIn(">录像 <",queue)
        control=html.split('<section class="consoleWork attemptControl"',1)[1].split('<aside class="consoleReplay"',1)[0]
        self.assertIn('class="declarationEdit"',control)
        self.assertIn('data-state="DNS"',control)
        self.assertIn('data-state="DNF"',control)
        self.assertIn('data-state="DSQ"',control)
        self.assertNotIn("退赛",control)
        self.assertNotIn("重跳",control)
        self.assertNotIn("未出发",control)

    def test_multi_jump_queue_labels_each_group_once(self):
        self.round.jumps=2
        self.round.save(update_fields=["jumps"])
        Attempt.objects.create(round=self.round,sequence=1,jump=2,bib="01",name="当前选手",code="bFF",dd=3,ramp="1")
        response=self.client.get(f"/?round={self.round.pk}")
        self.assertContains(response,'class="queueGroupTitle"',count=2)
        self.assertContains(response,'data-start-id=',count=3)

    def test_default_console_opens_the_meet_live_round_without_changing_it(self):
        meet=Meeting.objects.create(title="当前比赛",live_round=self.round.pk)
        self.round.event.meeting=meet
        self.round.event.save(update_fields=["meeting"])
        old=Round.objects.create(event=self.round.event,name="旧轮次",group="女子",discipline="AE",basis="规程",quota=0)
        meet.live_round=old.pk;meet.save(update_fields=["live_round"])
        response=self.client.get("/",HTTP_HOST="127.0.0.1")
        self.assertEqual(response.context["selection"],old)
        self.assertContains(response,'id="recorder"')
        meet.refresh_from_db();self.assertEqual(meet.live_round,old.pk)
        self.assertEqual(self.client.get("/?page=entries").context["selection"],self.round)

    def test_browsing_another_round_has_a_return_to_the_live_recorder(self):
        meet=Meeting.objects.create(title="当前比赛",live_round=self.round.pk)
        self.round.event.meeting=meet
        self.round.event.save(update_fields=["meeting"])
        old=Round.objects.create(event=self.round.event,name="旧轮次",group="女子",discipline="AE",basis="规程",quota=0)
        response=self.client.get(f"/?round={old.pk}")
        self.assertEqual(response.context["selection"],old)
        self.assertNotContains(response,'id="recorder"')
        self.assertContains(response,f'href="/?page=desk&amp;round={self.round.pk}">返回现场</a>')
        self.assertContains(response,">返回现场</a>")

    def test_current_athlete_video_link_keeps_recording_available(self):
        from urllib.parse import parse_qs,urlparse
        response=self.client.get(f"/?round={self.round.pk}&replay={self.current.pk}",HTTP_HOST="127.0.0.1")
        self.assertEqual(parse_qs(urlparse(response.context["replay_url"]).query)["history"],["0"])
        self.assertContains(response,">返回现场</a>")
        previous=Attempt.objects.create(round=self.round,sequence=3,bib="03",name="已赛选手",status="已公布",dd=3)
        response=self.client.get(f"/?round={self.round.pk}&replay={previous.pk}",HTTP_HOST="127.0.0.1")
        self.assertEqual(parse_qs(urlparse(response.context["replay_url"]).query)["history"],["1"])

    def test_horizontal_navigation_keeps_every_page_and_round_context(self):
        for page in ("desk","library","rules","entries","starts","rank","reports","devices","network","audit"):
            response=self.client.get(f"/?page={page}&round={self.round.pk}")
            self.assertContains(response,'class="adminHeader"',count=1)
            self.assertContains(response,'aria-label="主导航"',count=1)
            self.assertNotContains(response,'class="eventbox"')
            for key in ("desk","library","rules","entries","starts","rank","reports","devices","network","audit"):
                self.assertContains(response,f'href="/?page={key}&amp;round={self.round.pk}"')
        self.assertContains(self.client.get("/setup/new/"),'class="adminHeader"')

    def test_inspecting_a_queue_row_does_not_activate_it(self):
        response=self.client.get(f"/?round={self.round.pk}&inspect={self.next.pk}")
        self.assertEqual(response.context["control_attempt"].pk,self.next.pk)
        self.assertEqual(response.context["active"].pk,self.current.pk)
        self.next.refresh_from_db()
        self.assertEqual(self.next.status,"就绪")
        self.assertContains(response,'class="returnCurrent"')
        other=Round.objects.create(event=self.round.event,name="决赛",group="男子",discipline="AE",quota=0,basis="规程")
        outside=Attempt.objects.create(round=other,sequence=1,bib="03",name="其他轮次",dd=3)
        self.assertEqual(self.client.get(f"/?round={self.round.pk}&inspect={outside.pk}").status_code,404)

    def test_admin_can_enter_and_correct_separate_components_without_reason(self):
        url=f"/attempt/{self.current.pk}/"
        self.assertEqual(self.client.post(url,{"op":"card","seat":1,"part":["1.5","4.2","2.3"]}).status_code,302)
        saved=Scorecard.objects.get(attempt=self.current,seat=1)
        self.assertEqual(self.client.post(url,{"op":"correct","seat":1,"before":str(saved.values),"part":["1.7","4.3","2.5"]}).status_code,302)
        saved.refresh_from_db()
        self.assertEqual(saved.values,["1.7","4.3","2.5"])
        self.assertEqual(self.client.post(url,{"op":"correct","seat":1,"before":str(["1.5","4.2","2.3"]),"part":["1.9","4.5","2.5"]}).status_code,409)

    def test_round_controls_share_one_toolbar_and_follow_real_state(self):
        path=f"/?round={self.round.pk}"
        response=self.client.get(path)
        self.assertContains(response,'class="roundState"',count=1)
        self.assertContains(response,">进行中</span>")
        self.assertContains(response,">暂停</button>")
        for text in ("准备本轮","恢复比赛","转为准备并暂停收分","轮次已打开"):
            self.assertNotContains(response,text)
        self.client.post(f"/attempt/{self.current.pk}/",{"op":"pause"})
        response=self.client.get(path)
        self.assertContains(response,">暂停</span>")
        self.assertContains(response,">恢复</button>")
        self.client.post(f"/attempt/{self.current.pk}/",{"op":"resume"})
        self.assertContains(self.client.get(path),">进行中</span>")
        self.client.post(f"/round/{self.round.pk}/control/",{"op":"prepare"})
        response=self.client.get(path)
        self.assertContains(response,">准备</span>")
        self.assertContains(response,">开始</button>")
        self.client.post(f"/round/{self.round.pk}/control/",{"op":"start"})
        self.client.post(f"/attempt/{self.current.pk}/",{"op":"DNS"})
        self.client.post(f"/attempt/{self.next.pk}/",{"op":"activate"})
        self.client.post(f"/attempt/{self.next.pk}/",{"op":"DNF"})
        self.client.post(f"/attempt/{self.next.pk}/",{"op":"finish"})
        response=self.client.get(path)
        self.assertContains(response,">已完赛</span>")
        self.assertContains(response,">晋级</a>")

    def test_sync_seats_show_only_their_own_component_inputs(self):
        self.round.discipline="AES"
        self.round.seats=7
        self.round.precision="full"
        self.round.method="middle"
        self.round.save()
        response=self.client.get(f"/?round={self.round.pk}")
        self.assertContains(response,'class="deskScoreInput"',count=27)
        self.assertContains(response,"起跳")
        self.assertContains(response,"落区")

    def test_published_cards_can_be_corrected_from_selected_record(self):
        for n in range(1,6):
            self.client.post(f"/attempt/{self.current.pk}/",{"op":"card","seat":n,"part":["1.5","4.2","2.3"]})
        self.assertEqual(self.client.post(f"/attempt/{self.next.pk}/",{"op":"activate"}).status_code,302)
        response=self.client.get(f"/?round={self.round.pk}&inspect={self.current.pk}")
        self.assertNotContains(response,'value="withdraw"')
        self.assertTrue(all(row["editable"] for row in response.context["score_rows"]))
        saved=Scorecard.objects.get(attempt=self.current,seat=1)
        self.assertEqual(self.client.post(f"/attempt/{self.current.pk}/",{"op":"correct","seat":1,"before":str(saved.values),"part":["1.7","4.3","2.5"]}).status_code,302)
        self.current.refresh_from_db()
        self.next.refresh_from_db()
        self.assertEqual((self.current.status,self.next.status),("已公布","收分中"))
        from .models import Bulletin
        published=Bulletin.objects.filter(round=self.round).latest("version")
        self.assertEqual(published.content["rows"][0]["cards"][0]["values"],["1.7","4.3","2.5"])

    def test_published_declaration_change_updates_the_published_score(self):
        for n in range(1,6):
            self.client.post(f"/attempt/{self.current.pk}/",{"op":"card","seat":n,"part":["1.5","4.2","2.3"]})
        self.client.post(f"/attempt/{self.next.pk}/",{"op":"activate"})
        response=self.client.post(f"/attempt/{self.current.pk}/",{"op":"correct_declaration","code":"bFF","dd":"4","dd_mode":"manual","ramp":"2"})
        self.assertEqual(response.status_code,302)
        self.current.refresh_from_db()
        self.assertEqual(self.current.status,"已公布")
        from .models import Bulletin
        row=Bulletin.objects.filter(round=self.round).latest("version").content["rows"][0]
        self.assertEqual((row["dd"],row["score"],row["ramp"]),("4.0000","96.00","2"))
