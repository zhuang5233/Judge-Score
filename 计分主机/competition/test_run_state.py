from django.test import TestCase, Client
from django.contrib.auth.models import User, Group
from .models import Meeting, Event, Round, Attempt, Device, Scorecard, Bulletin


class RunStateFlow(TestCase):
    def setUp(self):
        self.admin=User.objects.create_superuser("phase-admin")
        self.client.force_login(self.admin)
        self.meeting=Meeting.objects.create(title="阶段联测")
        self.event=Event.objects.create(meeting=self.meeting,title="个人",date="2026-12-05")
        self.r=Round.objects.create(event=self.event,group="男子",name="预赛",discipline="AE",quota=1,basis="测试")
        self.a=Attempt.objects.create(round=self.r,sequence=1,bib="01",name="选手",code="bFF",dd=3,ramp="1")
        self.judge=User.objects.create_user("phase-judge",is_staff=True)
        self.judge.groups.add(Group.objects.get(name="J1"))
        Device.objects.create(event=self.event,account=self.judge,position="J1",paired=True)
        self.terminal=Client()
        self.terminal.force_login(self.judge)
        self.control=f"/round/{self.r.pk}/control/"
        self.action=f"/attempt/{self.a.pk}/"

    def test_prepare_start_finish_and_reopen(self):
        self.assertEqual(self.client.post(self.control,{"op":"prepare"}).status_code,302)
        self.assertContains(self.terminal.get("/"),"选手")
        self.assertContains(self.terminal.get("/"),"准备阶段")
        self.assertEqual(self.terminal.post(self.action,dict(op="card",seat=1,values="1 4 2")).status_code,409)
        self.assertFalse(Scorecard.objects.exists())
        self.assertEqual(self.client.post(self.control,{"op":"start"}).status_code,302)
        self.assertNotContains(self.client.get(f"/?round={self.r.pk}"),"确认实际出发")
        self.assertEqual(self.terminal.post(self.action,dict(op="card",seat=1,values="1 4 2",reason="分卡")).status_code,302)
        self.assertContains(self.terminal.get("/"),'id="card"')
        self.assertNotContains(self.terminal.get("/"),"本席收分记录")
        self.assertEqual(self.terminal.post(self.action,dict(op="card",seat=1,values="1.5 4 2",reason="修改",card_before='["1", "4", "2"]')).status_code,302)
        self.assertEqual(Scorecard.objects.get(attempt=self.a,seat=1).values,["1.5","4","2"])
        self.assertEqual(self.terminal.post(self.action,dict(op="card",seat=1,values="1.8 4 2",reason="旧页面",card_before='["1", "4", "2"]')).status_code,409)
        for seat in range(2,6):
            self.assertEqual(self.client.post(self.action,dict(op="card",seat=seat,values="1 4 2")).status_code,302)
        self.r.refresh_from_db()
        self.assertEqual(self.r.phase,"开始")
        self.assertEqual(self.client.post(self.action,dict(op="confirm")).status_code,302)
        self.r.refresh_from_db()
        self.assertEqual(self.r.phase,"完赛")
        self.assertContains(self.terminal.get("/"),'id="card"')
        self.client.post(self.control,dict(op="prepare"))
        self.r.refresh_from_db()
        self.assertEqual(self.r.phase,"完赛")
        self.assertEqual(self.client.post(self.action,dict(op="publish")).status_code,302)

    def test_touch_scoring_does_not_request_the_system_keyboard(self):
        self.client.post(self.control,{"op":"start"})
        page=self.terminal.get("/")
        self.assertContains(page,'inputmode="none"',count=3)
        self.assertContains(page,'readonly',count=3)
        self.assertNotContains(page,'inputmode="numeric"')
        self.assertContains(page,'aria-label="触屏数字键盘"')
        self.assertNotContains(page,'navigation.css')
        self.assertNotContains(page,'class="adminHeader"')

    def test_chief_uses_empty_score_cells_and_seat_submission_states(self):
        user=User.objects.create_user("chief-seat-states",is_staff=True)
        user.groups.add(Group.objects.get(name="裁判长"))
        Device.objects.create(event=self.event,account=user,position="裁判长",paired=True)
        chief=Client()
        chief.force_login(user)
        self.client.post(self.control,{"op":"start"})
        page=chief.get("/")
        self.assertNotContains(page,"待收")
        self.assertContains(page,'class="seatState pending"',count=5)
        self.assertContains(page,'class="scoreAwaiting"',count=20)
        self.client.post(self.action,dict(op="card",seat=1,values="0 4 2"))
        page=chief.get("/")
        self.assertNotContains(page,"待收")
        self.assertContains(page,'class="seatState received"',count=1)
        self.assertContains(page,'class="seatState pending"',count=4)
        self.assertContains(page,'class="scoreAwaiting"',count=16)
        self.assertEqual(page.context["matrix"][0][1][0][0],"0")
        self.assertContains(page,"已收 1 / 5")

    def test_switch_preserves_unfinished_cards(self):
        self.client.post(self.control,{"op":"start"})
        self.client.post(self.action,dict(op="card",seat=1,values="1 4 2"))
        other=Round.objects.create(event=self.event,group="女子",name="预赛",discipline="AE",quota=1,basis="测试")
        a=Attempt.objects.create(round=other,sequence=1,bib="02",name="女选手",code="bFF",dd=3,ramp="1")
        self.assertEqual(self.client.post(f"/round/{other.pk}/control/",dict(op="prepare")).status_code,302)
        self.assertContains(self.terminal.get("/"),"女选手")
        self.assertEqual(self.terminal.post(self.action,dict(op="card",seat=1,values="1 4 2")).status_code,409)
        self.client.post(self.control,dict(op="start"))
        self.a.refresh_from_db()
        self.assertEqual(self.a.status,"收分中")
        self.assertEqual(Scorecard.objects.filter(attempt=self.a).count(),1)
        self.assertEqual(self.client.post(self.action,dict(op="DNF")).status_code,302)
        self.r.refresh_from_db()
        self.assertEqual(self.r.phase,"完赛")

    def test_all_seats_can_correct_until_next_athlete(self):
        following=Attempt.objects.create(round=self.r,sequence=2,bib="02",name="下一位",code="bFF",dd=3,ramp="1")
        self.client.post(self.control,{"op":"start"})
        terminals={1:self.terminal}
        for seat in range(2,6):
            judge=User.objects.create_user(f"correction-j{seat}",is_staff=True)
            judge.groups.add(Group.objects.get(name=f"J{seat}"))
            Device.objects.create(event=self.event,account=judge,position=f"J{seat}",paired=True)
            terminals[seat]=Client()
            terminals[seat].force_login(judge)
        for seat,terminal in terminals.items():
            self.assertEqual(terminal.post(self.action,dict(op="card",seat=seat,values="1 4 2",reason="本席提交")).status_code,302)
        self.assertEqual(Scorecard.objects.filter(attempt=self.a).count(),5)
        for seat,terminal in terminals.items():
            self.assertEqual(terminal.post(self.action,dict(op="card",seat=seat,values="1.5 4 2",reason="本席修改")).status_code,302)
        self.assertEqual(self.client.post(self.action,{"op":"confirm"}).status_code,302)
        for seat,terminal in terminals.items():
            self.assertContains(terminal.get("/"),'id="card"')
            self.assertEqual(terminal.post(self.action,dict(op="card",seat=seat,values="1.6 4 2",reason="确认后修改")).status_code,302)
            self.a.refresh_from_db()
            self.assertEqual(self.a.status,"收分中")
            self.assertIsNone(self.a.score)
            self.assertEqual(self.client.post(self.action,{"op":"confirm"}).status_code,302)
        self.assertEqual(self.client.post(f"/attempt/{following.pk}/",{"op":"activate"}).status_code,302)
        for seat,terminal in terminals.items():
            self.assertContains(terminal.get("/"),"下一位")
            self.assertEqual(terminal.post(self.action,dict(op="card",seat=seat,values="1.7 4 2",reason="旧页面修改")).status_code,409)
        self.assertEqual(Scorecard.objects.filter(attempt=self.a,values=["1.6","4","2"]).count(),5)

    def test_last_athlete_is_editable_until_finish_and_publication(self):
        self.client.post(self.control,{"op":"start"})
        self.terminal.post(self.action,dict(op="card",seat=1,values="1 4 2",reason="本席提交"))
        for seat in range(2,6):
            self.client.post(self.action,dict(op="card",seat=seat,values="1 4 2"))
        self.client.post(self.action,{"op":"confirm"})
        self.assertFalse(Bulletin.objects.filter(round=self.r).exists())
        self.assertContains(self.terminal.get("/"),'id="card"')
        self.assertEqual(self.terminal.post(self.action,dict(op="card",seat=1,values="1.5 4 2",reason="本席修改")).status_code,302)
        self.r.refresh_from_db()
        self.a.refresh_from_db()
        self.assertEqual((self.r.phase,self.a.status),("开始","收分中"))
        self.assertFalse(Bulletin.objects.filter(round=self.r).exists())
        self.assertEqual(self.client.post(self.action,{"op":"confirm"}).status_code,302)
        self.r.refresh_from_db()
        self.assertEqual(self.r.phase,"完赛")
        self.assertEqual(self.client.post(self.action,{"op":"finish"}).status_code,302)
        self.assertNotContains(self.terminal.get("/"),'id="card"')
        self.assertEqual(Bulletin.objects.filter(round=self.r).latest("version").content["rows"][0]["cards"][0]["values"],["1.5","4","2"])

    def test_next_selection_publishes_latest_cards_and_announcer_waits(self):
        self.a.unit="首位代表队"
        self.a.save(update_fields=["unit"])
        following=Attempt.objects.create(round=self.r,sequence=2,bib="02",name="下一位",code="bFF",dd=3,ramp="1")
        self.client.post(self.control,{"op":"start"})
        viewers={}
        for position in ("裁判长","播报员"):
            user=User.objects.create_user(position,is_staff=True)
            user.groups.add(Group.objects.get(name=position))
            Device.objects.create(event=self.event,account=user,position=position,paired=True)
            viewers[position]=Client()
            viewers[position].force_login(user)
        public_before=viewers["播报员"].get(f"/live/{self.r.pk}/?once=1").json()
        for seat in range(1,5):
            self.client.post(self.action,dict(op="card",seat=seat,values="1 4 2"))
        self.assertEqual(self.client.post(f"/attempt/{following.pk}/",{"op":"activate"}).status_code,400)
        following.refresh_from_db()
        self.assertEqual(following.status,"就绪")
        self.assertFalse(Bulletin.objects.filter(round=self.r).exists())
        self.client.post(self.action,dict(op="card",seat=5,values="1 4 2"))
        self.terminal.post(self.action,dict(op="card",seat=1,values="1.5 4 2",reason="本席修改"))
        chief=viewers["裁判长"].get("/")
        self.assertContains(chief,"已收 5 / 5")
        self.assertContains(chief,"1.5")
        self.assertNotContains(chief,"复算")
        self.assertNotContains(chief,'value="confirm"')
        self.assertEqual(viewers["裁判长"].post(self.action,{"op":"confirm"}).status_code,403)
        self.assertEqual(self.client.post(self.action,{"op":"publish"}).status_code,409)
        public=viewers["播报员"].get("/")
        self.assertEqual(public.context["identity"]["id"],self.a.pk)
        self.assertNotContains(public,"查看已公布分卡")
        self.assertEqual(viewers["播报员"].get(f"/live/{self.r.pk}/?once=1").json(),public_before)
        self.assertEqual(self.client.post(f"/attempt/{following.pk}/",{"op":"activate"}).status_code,302)
        self.a.refresh_from_db()
        following.refresh_from_db()
        self.assertEqual((self.a.status,following.status),("已公布","收分中"))
        public=viewers["播报员"].get("/")
        self.assertEqual(public.context["identity"]["id"],following.pk)
        self.assertEqual(public.context["last"]["id"],self.a.pk)
        self.assertEqual(public.context["published_cards"][0][1][0][1],"1.5")
        self.assertContains(public,"查看已公布分卡")
        html=public.content.decode()
        left=html.split('<section class="casterCurrent"',1)[1].split('<section class="publicRank"',1)[0]
        right=html.split('<section class="publicRank"',1)[1]
        self.assertNotIn("63.00",left)
        self.assertNotIn("已公布名次",left)
        self.assertNotIn("查看已公布分卡",left)
        self.assertIn("63.00",right)
        self.assertIn('class="publishedCurrent" aria-current="true"',right)
        self.assertIn("<th>单位</th>",right)
        self.assertIn("<td>首位代表队</td>",right)
        self.assertIn("<small>首位代表队</small>",right)
        self.assertNotIn("最新公布",right)
        self.assertEqual(self.terminal.post(self.action,dict(op="card",seat=1,values="1.6 4 2",reason="旧页面")).status_code,409)

    def test_announcer_full_queue_and_second_jump_highlight(self):
        self.r.jumps=2
        self.r.save(update_fields=["jumps"])
        for jump in (1,2):
            for sequence in range(1,10):
                if (jump,sequence)==(1,1):
                    continue
                Attempt.objects.create(round=self.r,jump=jump,sequence=sequence,bib=str(sequence),name=f"队员{sequence}",code="bFF",dd=3,ramp="1")
        caster=User.objects.create_user("queue-caster",is_staff=True)
        caster.groups.add(Group.objects.get(name="播报员"))
        Device.objects.create(event=self.event,account=caster,position="播报员",paired=True)
        terminal=Client();terminal.force_login(caster)
        self.client.post(self.control,{"op":"start"})
        page=terminal.get("/")
        self.assertEqual(len(page.context["upcoming"]),18)
        self.assertEqual(page.context["identity"]["id"],self.a.pk)
        self.assertNotIn("score",page.context["identity"])
        self.assertNotIn("score",page.context["upcoming"][0])
        self.assertContains(page,'class="currentStart" aria-current="true"',count=1)
        self.assertContains(page,"等待成绩公布")
        first_jump=list(Attempt.objects.filter(round=self.r,jump=1).order_by("sequence"))
        second=Attempt.objects.get(round=self.r,jump=2,sequence=1)
        for index,attempt in enumerate(first_jump):
            self.client.post(f"/attempt/{attempt.pk}/",{"op":"DNS"})
            target=first_jump[index+1] if index+1<len(first_jump) else second
            self.assertEqual(self.client.post(f"/attempt/{target.pk}/",{"op":"activate"}).status_code,302)
        page=terminal.get("/")
        self.assertEqual(len(page.context["upcoming"]),9)
        self.assertEqual(page.context["identity"]["id"],second.pk)
        self.assertEqual(page.context["identity"]["jump"],2)
        self.assertContains(page,'class="currentStart" aria-current="true"',count=1)
        self.assertNotEqual(page.context["identity"]["id"],page.context["last"]["id"])
        rows=list(page.context["upcoming"])
        self.assertEqual([row["jump"] for row in rows],[2]*9)
