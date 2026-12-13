from decimal import Decimal
from django.contrib.auth.models import User,Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from .models import Meeting,Event,Round,Registration,Attempt,Declaration,Bulletin,Scorecard,Record


class IndependentMeetFlow(TestCase):
    def setUp(self):
        self.admin=User.objects.create_superuser("meet-operator")
        self.client.force_login(self.admin)
        details=dict(date="2026-12-04",end_date="2026-12-06",venue="测试场地")
        self.meet=Meeting.objects.create(title="冬季赛",details=details)
        self.event=Event.objects.create(meeting=self.meet,title="个人赛",kind="AE",format_name="each",**details)
        self.params=dict(event=self.event,group="女子",discipline="AE",basis="本场",dd_table="fis20230623")
        self.qual=Round.objects.create(phase="开始",**self.params,name="预赛",quota=1,next_phase="决赛")
        self.final=Round.objects.create(phase="开始",**self.params,name="决赛",quota=0)
        self.url=f"/round/{self.qual.pk}/"

    def register(self):
        for _ in range(2):
            file=SimpleUploadedFile("roster.csv","编号,姓名,单位,性别\nA,张宁,甲队,女\nB,张宁,乙队,女".encode())
            self.assertContains(self.client.post(self.url+"entries/import/",dict(file=file)),"确认整批导入")
            self.assertEqual(self.client.post(self.url+"entries/import/",dict(confirm="1")).status_code,302)
        self.assertEqual(Registration.objects.count(),2)
        self.assertEqual(self.client.post(self.url+"assign/").status_code,302)
        return Registration.objects.get(code="A")

    def test_registration_declaration_draw_start_and_correction(self):
        row=self.register()
        self.assertEqual(Attempt.objects.filter(round=self.qual).count(),2)
        self.assertFalse(Attempt.objects.filter(round=self.final).exists())
        declares=self.url+"declarations/"
        csv="编号,轮次,跳次,动作,台号,栏别,DD\nA,预赛,1,bFdFdF,2,女,\nA,决赛,1,custom,3,女,3.55"
        response=self.client.post(declares,dict(sheet=SimpleUploadedFile("队伍.csv",csv.encode())))
        self.assertEqual(response.status_code,302,response.content)
        self.assertFalse(Attempt.objects.filter(round=self.final).exists())
        new_csv=f"号码布,轮次,跳次,动作,台号,栏别,DD\n{row.bib},决赛,1,custom,3,女,3.55"
        response=self.client.post(declares,dict(sheet=SimpleUploadedFile("按号码布.csv",new_csv.encode())))
        self.assertEqual(response.status_code,302,response.content)
        a=Attempt.objects.get(round=self.qual,registration=row)
        self.assertEqual(a.dd,Decimal("5.4060"))
        self.assertEqual(self.client.post(self.url+"draw/",dict(version="0",ordered="2 1")).status_code,302)
        a.refresh_from_db()
        self.assertEqual(a.sequence,2)
        self.assertEqual(self.client.post(self.url+"control/",dict(op="start")).status_code,302)
        def post(op,**kw):
            return self.client.post(f"/attempt/{a.pk}/",dict(op=op,**kw))
        self.assertEqual(post("activate").status_code,302)
        edit=dict(code=a.code,ramp="3",dd_category="F")
        self.assertEqual(post("edit",**edit,dd_mode="manual",dd_for=a.code,dd="3.55").status_code,302)
        self.assertEqual(post("edit",**edit).status_code,302)
        self.assertEqual(post("depart").status_code,302)
        self.assertEqual(post("edit",**edit).status_code,409)
        for n in range(1,6):self.assertEqual(post("card",seat=n,values="2 4 2").status_code,302)
        self.assertEqual(post("confirm").status_code,302)
        self.assertEqual(post("publish").status_code,409)
        other=Attempt.objects.get(round=self.qual,bib="2")
        self.assertEqual(self.client.post(f"/attempt/{other.pk}/",dict(op="activate")).status_code,302)
        first=Bulletin.objects.get(round=self.qual)
        self.assertEqual(post("correct_declaration",**edit,dd_mode="restore").status_code,302)
        a.refresh_from_db()
        self.assertEqual((a.start_snapshot["dd"],a.dd,a.status),("3.5500",Decimal("5.4060"),"已公布"))
        self.assertEqual(Bulletin.objects.filter(round=self.qual).latest("version").content["rows"][0]["dd"],"5.4060")
        self.assertEqual(Bulletin.objects.get(pk=first.pk).content["rows"][0]["dd"],"3.5500")
        other=Attempt.objects.get(round=self.qual,bib="2")
        for op in ("activate","DNS","publish"):
            self.assertEqual(self.client.post(f"/attempt/{other.pk}/",dict(op=op)).status_code,302)
        res=self.client.post(self.url+"advance/",dict(target=self.final.pk))
        self.assertEqual(res.status_code,302,res.content)
        finalist=Attempt.objects.get(round=self.final)
        self.assertEqual((finalist.registration_id,finalist.code,finalist.dd,finalist.ramp),(row.pk,"custom",Decimal("3.55"),"3"))
        edition=self.qual.bulletin_set.latest("version")
        self.assertEqual(self.client.post(self.url+"standings/",dict(version=edition.version,bib=a.bib,score="99.50",rank=1)).status_code,302)
        self.assertEqual(self.qual.bulletin_set.latest("version").content["standings"][0]["score"],"99.50")

    def test_browse_and_live_device_scope(self):
        from .models import Device
        from django.utils import timezone
        judge=User.objects.create_user("j1-test",is_staff=True)
        judge.groups.add(Group.objects.get(name="J1"))
        Device.objects.create(event=self.event,account=judge,position="J1",paired=True)
        second=Event.objects.create(meeting=self.meet,kind="AES",title="双人正式赛",**self.meet.details)
        pair=Round.objects.create(phase="开始",event=second,discipline="AES",group="女子",name="双人决赛",basis="本场",quota=0,precision="full")
        self.client.post(self.url+"control/",dict(op="prepare"))
        self.assertNotContains(self.client.get(f"/?round={pair.pk}"),'id="recorder"')
        self.meet.refresh_from_db();self.assertEqual(self.meet.live_round,self.qual.pk)
        self.client.post(f"/round/{pair.pk}/control/",dict(op="prepare"))
        self.client.force_login(judge)
        self.assertContains(self.client.get(f"/?round={self.qual.pk}"),"双人决赛")
        self.assertEqual(self.client.post(self.url+"control/",dict(op="prepare")).status_code,403)

    def test_bad_bulk_sheet_rolls_back_and_other_event_is_isolated(self):
        row=self.register()
        csv="编号,轮次,跳次,动作,台号,栏别,DD\nA,预赛,1,bFdFdF,2,女,\nA,其他比赛,1,bFdFdF,3,女,"
        res=self.client.post(self.url+"declarations/",dict(sheet=SimpleUploadedFile("all.csv",csv.encode())))
        self.assertEqual(res.status_code,400)
        self.assertFalse(Declaration.objects.exists())
        self.assertIsNone(Attempt.objects.get(registration=row).dd)

    def test_five_seats_chief_and_announcer(self):
        from django.test import Client
        from .models import Device
        from django.utils import timezone
        row=self.register()
        a=Attempt.objects.get(registration=row)
        self.client.post(self.url+"control/",dict(op="start"))
        self.client.post(f"/attempt/{a.pk}/",dict(op="edit",code="bFdFdF",dd_category="F",ramp="3"))
        self.client.post(f"/attempt/{a.pk}/",dict(op="activate"))
        seats={}
        for job in ["J1","J2","J3","J4","J5","裁判长","播报员"]:
            user=User.objects.create_user("岗位"+job,is_staff=True)
            user.groups.add(Group.objects.get(name=job))
            Device.objects.create(account=user,event=self.event,position=job,paired=True)
            seats[job]=Client()
            seats[job].force_login(user)
        self.assertContains(seats["J1"].get("/"),'id="card"')
        for i in range(1,6):
            response=seats[f"J{i}"].post(f"/attempt/{a.pk}/",dict(op="card",seat=i,part=["2","4","2"],reason="本席确认"))
            self.assertEqual(response.status_code,302)
        self.assertContains(seats["裁判长"].get("/"),"已收 5 / 5")
        self.assertNotContains(seats["裁判长"].get("/"),"复算")
        self.assertNotContains(seats["播报员"].get("/"),"129.74")
        self.assertEqual(seats["裁判长"].post(f"/attempt/{a.pk}/",dict(op="confirm",reason="本轮分卡核对")).status_code,403)
        self.assertNotContains(seats["播报员"].get("/"),"129.74")
        following=Attempt.objects.filter(round=self.qual,status="就绪").first()
        self.assertEqual(self.client.post(f"/attempt/{following.pk}/",dict(op="activate")).status_code,302)
        self.assertContains(seats["播报员"].get("/"),"129.74")
        self.assertContains(seats["J1"].get(self.url+"viewer/"),"replayView=")

    def test_draw_preview_and_lineup_revisions(self):
        self.register()
        res=self.client.post(self.url+"draw/",dict(version="0",ordered="2 1",preview="1"))
        self.assertContains(res,"确认顺序并发布")
        self.assertFalse(self.qual.startlist_set.exists())
        data=dict(version="0",ticket=res.context["ticket"])
        self.assertEqual(self.client.post(self.url+"draw/",data).status_code,302)
        self.assertEqual(self.client.post(self.url+"draw/",data).status_code,302)
        self.assertEqual(self.qual.startlist_set.count(),1)
        a=Attempt.objects.get(round=self.qual,bib="2")
        a.status="收分中";a.save()
        url=self.url+"lineup/"
        revision=self.client.get(url).context["revision"]
        self.assertEqual(self.client.post(url,dict(order="2",revision=revision)).status_code,302)
        self.assertEqual(list(Attempt.objects.values_list("bib","status")),[("2","收分中")])
        self.assertEqual(self.client.post(url,dict(order="1 2",revision=revision)).status_code,409)
        self.assertTrue(Attempt.all_attempts.filter(bib="1",status="取消编排").exists())

    def test_meeting_backup_restores_separate_children_and_declared_final(self):
        row=self.register()
        Declaration.objects.create(registration=row,round=self.final,jump=1,code="test",ramp="2",dd="4.25",dd_manual=True)
        Event.objects.create(meeting=self.meet,title="双人",kind="AES",**self.meet.details)
        export=self.client.post("/library/export/",dict(meet=self.meet.pk,password="local-test"))
        self.assertEqual(export.status_code,200)
        def restore(**data):
            return self.client.post("/library/import/",dict(backup=SimpleUploadedFile("event.aeb",export.content),password="local-test",**data))
        token=restore().json()["token"]
        self.assertEqual(restore(op="restore",token=token).status_code,200)
        copy=Meeting.objects.exclude(pk=self.meet.pk).get()
        self.assertEqual(copy.event_set.count(),2)
        pasted=Declaration.objects.get(round__event__meeting=copy)
        self.assertTrue(pasted.dd_manual)
        self.assertNotEqual(pasted.registration_id,row.pk)
