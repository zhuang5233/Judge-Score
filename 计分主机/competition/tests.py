from django.test import TestCase
from django.contrib.auth.models import Group,User
from .rules import result
from .models import Event,Round,Attempt,Scorecard
class HostFlow(TestCase):
    def test_fis_handbook_6003_official_example(self):
        # FIS Judging Handbook, November 2026, 6003.1.1, page 6.
        rows=[["1.6","4.5","2.4"],["1.7","4.2","2.3"],
              ["1.9","4.3","2.4"],["1.7","4.4","2.2"],["1.8","4.6","2.5"]]
        self.assertEqual(str(result(rows,"3.525","AE")),"89.88")

    def test_aerials_discard_each_component_before_applying_dd(self):
        rows=[["1.5","4.5","2.3"],["1.5","4.4","2.3"],
              ["1.8","4.4","2.1"],["1.5","2.5","2.2"],["1.4","2.2","2.2"]]
        for discipline in ("AE","AET"):
            self.assertEqual(str(result(rows,"3.5250",discipline)),"79.31")

    def test_round(self):
        admin=User.objects.create_superuser("host")
        chief=User.objects.create_user("chief",is_staff=True)
        chief.groups.add(Group.objects.get(name="裁判长"))
        e=Event.objects.create(title="邀请赛",venue="雪场",date="2026-11-21")
        r=Round.objects.create(phase="开始",event=e,name="决赛",discipline="AE",quota=0,basis="规程",group="男子")
        a=Attempt.objects.create(round=r,name="选手",bib="03",sequence=1,code="bFdFdF",dd="5.1000",ramp="2")
        self.client.force_login(admin)
        self.assertContains(self.client.get("/"),"出场队列")
        url=f"/attempt/{a.pk}/"
        def post(op,**data): return self.client.post(url,{"op":op,"reason":"测试",**data}).status_code
        self.assertEqual(post("activate"),302)
        for i in range(1,6):
            self.assertEqual(post("card",seat=i,values="1.8 4.1 1.4"),302)
        self.assertEqual(post("card",seat=1,values="1.8 4.1 1.4"),400)
        self.assertEqual(Scorecard.objects.count(),5)
        self.client.force_login(chief)
        self.assertEqual(post("confirm"),403)
        self.client.force_login(admin)
        self.assertEqual(post("publish"),302)
        self.assertContains(self.client.get(f"/results/{r.pk}.csv"),"111.69")

    def test_sync(self):
        rows=[[2,4,2],[1.2,3,1],[1.5,1.5,1.5,1,1],[1.5,1.5,1,1,1],[1.5,1.5,1.5,1,1]]
        self.assertEqual(str(result(rows,"3.525","AES","tenth")),"68.03")
        self.assertEqual(str(result(rows,"3.525","AES","full")),"68.10")

class DeliveryTests(TestCase):
    def setUp(self):
        self.host=User.objects.create_superuser("admin")
        self.client.force_login(self.host)
        self.e=Event.objects.create(title="完整性试验",venue="场地",date="2026-11-21")
        self.r=Round.objects.create(phase="开始",event=self.e,name="预赛",discipline="AE",quota=1,basis="测试规程",group="男子")
        self.a=Attempt.objects.create(round=self.r,name="甲",bib="01",sequence=1,code="bFdFdF",dd="5.1000",ramp="2")

    def test_publication_versions_and_advancement(self):
        from .models import Bulletin
        from io import BytesIO
        from openpyxl import load_workbook
        a=self.a
        for i in range(1,6):
            Scorecard.objects.create(attempt=a,seat=i,values=["1.8","4.1","1.4"],operator=self.host)
        a.status="已确认"
        a.score="111.69"
        a.save()
        path=f"/attempt/{a.pk}/"
        self.client.post(path,dict(op="publish",reason="发布"))
        first=Bulletin.objects.get()
        original=self.client.get(f"/bulletin/{first.pk}.csv").content
        self.assertEqual(self.client.post(path,dict(op="correct",seat=1,before=str(["1.8","4.1","1.4"]),values="2 5 3")).status_code,302)
        self.assertEqual(self.client.post(path,dict(op="publish")).status_code,302)
        self.assertEqual(self.client.get(f"/bulletin/{first.pk}.csv").content,original)
        latest=Bulletin.objects.latest("version")
        self.assertNotEqual(original,self.client.get(f"/bulletin/{latest.pk}.csv").content)
        book=load_workbook(BytesIO(self.client.get(f"/bulletin/{latest.pk}.xlsx").content))
        self.assertEqual(book.active["B3"].value,"01")
        self.assertTrue(self.client.get(f"/bulletin/{latest.pk}.pdf").content.startswith(b"%PDF"))
        target=Round.objects.create(phase="开始",event=self.e,name="决赛",discipline="AE",quota=0,basis="规程",group="男子")
        self.assertEqual(self.client.post(f"/round/{self.r.pk}/advance/",dict(target=target.pk)).status_code,302)
        self.assertEqual(Attempt.objects.get(round=target).bib,"01")

    def test_admin_actions_without_reason(self):
        from .models import Record
        url=f"/attempt/{self.a.pk}/"
        for op in ("activate","pause","resume","DNF","reopen","card","DSQ","publish"):
            data={"op":op}
            if op=="card":
                self.client.post(f"/round/{self.r.pk}/control/",dict(op="start"))
                data.update(seat=1,values="1.8 4.1 1.4")
            response=self.client.post(url,data)
            self.assertEqual(response.status_code,302,(op,response.content))
        self.a.refresh_from_db()
        self.assertEqual(self.a.outcome,"DSQ")
        logs=Record.objects.filter(operator=self.host,attempt=self.a)
        self.assertEqual(logs.exclude(note__startswith="比赛阶段").count(),9)
        self.assertTrue(logs.filter(note__startswith="reopen ·").exists())

    def test_scope_and_pair(self):
        from django.test import Client
        from .terminal_keys import direct_token
        from .models import Device
        self.client.post(f"/event/{self.e.pk}/issue/",dict(position="J1"))
        device=Device.objects.get(event=self.e,position="J1")
        path=f"/pair/{direct_token(device.pk,device.entry_seed)}/"
        judge=Client()
        self.assertEqual(judge.post(path).status_code,302)
        self.assertEqual(Client().post(path).status_code,302)
        self.client.post(f"/attempt/{self.a.pk}/",dict(op="activate",reason="开赛"))
        url=f"/attempt/{self.a.pk}/"
        payload=dict(op="card",reason="本席",values="1.8 4.1 1.4",seat=1)
        self.assertEqual(judge.post(url,payload).status_code,302)
        self.assertEqual(judge.post(url,payload).status_code,302)
        self.assertEqual(judge.post(url,{**payload,"seat":2}).status_code,403)
        self.assertEqual(Scorecard.objects.count(),1)
        self.client.post(f"/event/{self.e.pk}/issue/",dict(position="J1",name="新裁判"))
        self.assertEqual(judge.get("/").status_code,302)

    def test_mixed_team_and_seven_seats(self):
        from .ranking import ranking
        self.r.discipline="AET"
        rows=[dict(team="吉林",member=i+1,jump=1,name="甲",score=v,outcome="已确认" if v else "退赛") for i,v in enumerate(["75.12","82.34",""])]
        self.assertEqual(str(ranking(rows,self.r)[0]["score"]),"157.46")
        cards=[[1,3,2],[2,4,2],[2,4,2.5],[2,5,2.5]]+[[2,2,2,1,1]]*3
        self.assertEqual(str(result(cards,"3.15","AES","full","middle")),"76.54")
        self.assertEqual(str(result(cards,"3.15","AES","full","half")),"75.60")

    def test_stage_order_and_status_revision(self):
        from .models import Bulletin, StartList
        self.assertEqual(self.client.post(f"/round/{self.r.pk}/draw/",{"version":0}).status_code,302)
        path=f"/round/{self.r.pk}/startlist/"
        self.assertEqual(self.client.post(path).status_code,302)
        first=StartList.objects.latest("version")
        self.a.code="bFF"
        self.a.save()
        self.client.post(path)
        self.assertContains(self.client.get(f"/startlist/{first.pk}.html"),"bFdFdF")
        self.assertTrue(self.client.get(f"/startlist/{first.pk}.pdf").content.startswith(b"%PDF"))
        other=Attempt.objects.create(round=self.r,name="乙",bib="02",sequence=2,code="bFF",dd="3.15",ramp="1")
        def publish(a,score):
            a.score=score
            a.status="已确认"
            a.save()
            self.assertEqual(self.client.post(f"/attempt/{a.pk}/",dict(op="publish",reason="核对")).status_code,302)
        publish(self.a,"98.50")
        publish(other,"92.30")
        final=Round.objects.create(phase="开始",event=self.e,name="决赛",discipline="AE",quota=0,basis="规程",group="男子")
        self.client.post(f"/round/{self.r.pk}/advance/",dict(target=final.pk,basis="预赛前一名"))
        finalist=Attempt.objects.get(round=final)
        publish(finalist,"75.00")
        old=Bulletin.objects.get(round=final)
        self.assertEqual([(r["bib"],r["rank"]) for r in old.content["overall"]],[("01",1),("02",2)])
        pdf=self.client.get(f"/bulletin/{old.pk}.pdf").content
        url=f"/attempt/{finalist.pk}/"
        self.assertEqual(self.client.post(url,dict(op="correct_status",outcome="DNF",reason="裁定")).status_code,302)
        self.client.post(url,dict(op="publish",reason="发布更正"))
        self.assertEqual(Bulletin.objects.filter(round=final).latest("version").content["rows"][0]["score"],"")
        self.assertEqual(self.client.get(f"/bulletin/{old.pk}.pdf").content,pdf)

    def test_roles_view_only_published_result(self):
        for pos in ("播报员","裁判长"):
            user=User.objects.create_user(pos,is_staff=True)
            user.groups.add(Group.objects.get(name=pos))
            self.client.force_login(user)
            page=self.client.get("/")
            self.assertContains(page,"已公布排名" if pos=="播报员" else "已收")
            self.assertNotContains(page,"纸单补录")

    def test_frozen_difficulty_table(self):
        from .difficulty import difficulty
        from decimal import Decimal
        self.assertEqual(difficulty("bFdFdF","M"),Decimal("5.100"))
        self.assertEqual(difficulty("bFdFdF","F"),Decimal("5.406"))
        self.assertEqual(difficulty("bdFdFdF","F"),Decimal("6.0155"))
        self.r.dd_table="fis20230623"
        self.r.save()
        self.a.dd_category="F"
        self.a.full_clean()
        self.assertEqual(self.a.dd,Decimal("5.406"))

    def test_sync_roster_publication_lock_and_privacy(self):
        from .models import StartList,Bulletin
        from .teams import COLUMNS
        self.r.discipline="AES"
        self.r.domestic_roster=True
        self.r.precision="full"
        self.r.save()
        url=f"/round/{self.r.pk}/teams/"
        header=",".join(COLUMNS)
        members=[f"01,吉林,{slot},private-{i},01-{i},姓名{i},女,吉林" for i,slot in enumerate(["左","右","替补"],1)]
        def save(rows,version=0):
            return self.client.post(url,dict(version=version,members="\n".join([header,*rows])))
        self.assertEqual(save(members[:1]).status_code,400)
        self.assertEqual(save(members).status_code,302)
        self.assertEqual(save(members).status_code,409)
        draw=f"/round/{self.r.pk}/draw/"
        self.assertEqual(self.client.post(draw,dict(version=0)).status_code,302)
        self.assertEqual(self.client.post(draw,dict(version=0,basis="重复请求")).status_code,409)
        self.assertEqual(StartList.objects.get().content["draw"]["order"],["01"])
        self.assertEqual(self.client.post(f"/round/{self.r.pk}/startlist/").status_code,302)
        edition=StartList.objects.latest("version")
        self.assertContains(self.client.get(f"/startlist/{edition.pk}.html"),"姓名3")
        self.assertNotIn("private-",str(edition.content))
        self.assertEqual(save(members[:2],1).status_code,409)
        for op in ["activate","DNS","publish"]:
            self.assertEqual(self.client.post(f"/attempt/{self.a.pk}/",dict(op=op)).status_code,302)
        b=Bulletin.objects.get()
        self.assertContains(self.client.get(f"/bulletin/{b.pk}.html"),"姓名3")
        self.assertNotIn("private-",str(b.content))

    def test_mixed_roster_rejects_invalid_lineups(self):
        from .teams import COLUMNS,parse_members
        header=",".join(COLUMNS)
        rows=[f"A,吉林,{i},id-{i},0{i},队员{i},{sex},吉林" for i,sex in enumerate(["男","女","男"],1)]
        def parse(items): return parse_members("\n".join([header,*items]),"AET")
        self.assertEqual(len(parse(rows)),3)
        with self.assertRaises(ValueError): parse([r.replace("女","男") for r in rows])
        with self.assertRaises(ValueError): parse(rows+[rows[0].replace("A,","B,")])
        with self.assertRaises(ValueError): parse(rows+["A,吉林,替补,x,4,丁,男,吉林","A,吉林,替补,y,5,戊,男,吉林"])

    def test_domestic_team_qualification_to_final(self):
        from .models import Bulletin,StartList
        from .teams import COLUMNS
        chief=User.objects.create_user("reviewer",is_staff=True)
        chief.groups.add(Group.objects.get(name="裁判长"))
        for discipline,n,quota in [("AET",6,4),("AES",8,6)]:
            with self.subTest(discipline=discipline):
                options=dict(event=self.e,group=discipline,discipline=discipline,domestic_roster=True,
                             precision="full",basis="测试规程")
                src=Round.objects.create(phase="开始",**options,name="预赛",quota=quota,next_phase="决赛")
                final=Round.objects.create(phase="开始",**options,name="决赛",quota=0)
                records=[",".join(COLUMNS)]
                seq=0
                for i in range(n):
                    team=str(i+1)
                    unit=f"单位{i//2}"
                    slots=["1","2","3"] if discipline=="AET" else ["左","右"]
                    for j,slot in enumerate(slots):
                        bib=f"{team}-{j+1}"
                        name=f"运动员{bib}"
                        sex="女" if j==1 or discipline=="AES" else "男"
                        records.append(",".join([team,unit,slot,"id"+bib,bib,name,sex,unit]))
                        if discipline=="AET" or j==0:
                            seq+=1
                            Attempt.objects.create(round=src,sequence=seq,team=team if discipline=="AET" else "",
                                member=j+1 if discipline=="AET" else None,bib=bib if discipline=="AET" else team,
                                name=name if discipline=="AET" else "组合"+team,unit=unit,code="bFF",dd="3.1500",ramp="1")
                self.client.force_login(self.host)
                self.assertEqual(self.client.post(f"/round/{src.pk}/teams/",dict(version=0,members="\n".join(records))).status_code,302)
                self.assertEqual(self.client.post(f"/round/{src.pk}/draw/",dict(version=0,basis="现场抽签")).status_code,302)
                order=StartList.objects.get(round=src).content["draw"]["order"]
                self.assertEqual(set(order),{str(i+1) for i in range(n)})
                for phase in (src,final):
                    for a in Attempt.objects.filter(round=phase).order_by("sequence"):
                        url=f"/attempt/{a.pk}/"
                        def act(op,**data):
                            reply=self.client.post(url,dict(op=op,reason="测试核对",**data))
                            self.assertEqual(reply.status_code,302,reply.content)
                        act("activate")
                        team_number=int(a.team or a.bib)
                        for seat in range(1,6):
                            values="1 1 1 1 1" if discipline=="AES" and seat>=3 else f"1 {2+team_number/10:.1f} 2"
                            act("card",seat=seat,values=values)
                        self.client.force_login(chief)
                        self.assertEqual(self.client.post(url,dict(op="confirm")).status_code,403)
                        self.client.force_login(self.host)
                        if not Attempt.objects.filter(round=phase,status="就绪").exists():
                            act("finish")
                    if phase==src:
                        self.assertEqual(self.client.post(f"/round/{src.pk}/advance/",dict(target=final.pk,basis="前列晋级")).status_code,302)
                        actual=list(Attempt.objects.filter(round=final).order_by("sequence"))
                        keys=list(dict.fromkeys(a.team or a.bib for a in actual))
                        self.assertEqual(keys,[str(i) for i in range(n-quota+1,n+1)])
                        if discipline=="AET": self.assertEqual(actual[0].member,2)
                snapshot=Bulletin.objects.filter(round=final).latest("version")
                self.assertEqual(len(snapshot.content["overall"]),n)
                self.assertEqual(snapshot.content["overall"][0]["bib"],str(n))

    def test_five_role_scoring_desk(self):
        from django.test import Client
        def terminal(position):
            account=User.objects.create_user("terminal-"+position,is_staff=True)
            account.groups.add(Group.objects.get(name=position))
            browser=Client()
            browser.force_login(account)
            return browser
        self.r.discipline="AES"
        self.r.precision="full"
        self.r.save()
        path=f"/attempt/{self.a.pk}/"
        self.client.post(path,dict(op="activate",reason="开始"))
        judges=[terminal("J"+str(i)) for i in range(1,6)]
        chief=terminal("裁判长")
        speaker=terminal("播报员")
        for seat,judge in enumerate(judges,1):
            page=judge.get("/")
            parts=["2","4","2"] if seat<=2 else ["1","1.5","1.5","1","1"]
            self.assertContains(page,'name="part"',count=len(parts))
            self.assertContains(page,"视频回放")
            self.assertContains(page,"整对同步性" if seat>2 else ("左侧动作" if seat==1 else "右侧动作"))
            self.assertEqual(judge.post(path,dict(op="card",seat=seat,part=parts,reason="本席")).status_code,302)
            self.assertContains(judge.get("/"),"主机已收分卡")
        review=chief.get("/")
        self.assertContains(review,"已收 5 / 5")
        self.assertNotContains(review,"复算")
        self.assertContains(review,"落区")
        self.assertNotContains(speaker.get("/"),"查看已公布分卡")
        self.assertEqual(chief.post(path,dict(op="confirm",reason="核对")).status_code,403)
        self.client.post(path,dict(op="publish",reason="发布"))
        self.assertContains(speaker.get("/"),"查看已公布分卡")
        self.assertContains(speaker.get("/"),"104.04")
        self.assertEqual(judges[0].post(path,dict(op="card",seat=1,part=["2.0","4.0","2.0"],reason="重发")).status_code,302)
        self.assertEqual(judges[0].post(path,dict(op="card",seat=1,part=["1","4","2"],reason="重发")).status_code,409)
        self.assertEqual(Scorecard.objects.filter(attempt=self.a).count(),5)

    def test_admin_workspaces_and_draft(self):
        from .models import EventDraft
        for page in ("desk","rank","library","rules","entries","starts","reports","devices","audit"):
            response=self.client.get("/",dict(round=self.r.pk,page=page))
            self.assertContains(response,"主导航")
        self.assertContains(self.client.get("/setup/new/"),"校验规则并完成建赛")
        fields=dict(title="省赛草稿",op="draft",revision="0")
        response=self.client.post("/setup/new/",fields)
        draft=EventDraft.objects.get()
        self.assertEqual(response.status_code,302)
        self.assertFalse(Event.objects.filter(title="省赛草稿").exists())
        self.assertContains(self.client.get(response.url),"省赛草稿")
        self.assertEqual(self.client.post(response.url,fields).status_code,409)
        fields.update(group_plan='[["AE","男子"],["AE","女子"]]',title="省赛",date="2026-11-22",venue="雪场",op="save",revision=str(draft.revision))
        for prefix in ("rules","officials","measures"):
            fields[prefix+"-INITIAL_FORMS"]="0"
            fields[prefix+"-TOTAL_FORMS"]=str(int(prefix=="rules"))
        for k,v in dict(group="男子",name="决赛",discipline="AE",quota=0,jumps=1,seats=5,short_policy="actual",start_order="reverse",basis="本场规程",dd_table="local",aggregation="best",tie_policy="hold").items():fields["rules-0-"+k]=v
        self.assertContains(self.client.post(response.url,fields),"女子")
        self.assertFalse(Event.objects.filter(title="省赛").exists())
        fields["group_plan"]='[["AE","男子"]]'
        result=self.client.post(response.url,fields)
        self.assertEqual(result.status_code,302,result.content[:800])
        self.assertFalse(EventDraft.objects.exists())
        self.assertTrue(Round.objects.filter(event__title="省赛",name="决赛").exists())
        event=Event.objects.get(title="省赛")
        edit=f"/setup/event/{event.pk}/"
        fields.update(revision=self.client.get(edit).context["revision"])
        fields["rules-INITIAL_FORMS"]="1"
        fields["rules-0-id"]=str(event.round_set.get().pk)
        fields["rules-0-basis"]="本场补充规程"
        preview=self.client.post(edit,fields)
        self.assertTrue(preview.context["confirmation"])
        fields["accept"]=preview.context["confirmation"]
        self.assertEqual(self.client.post(edit,fields).status_code,302)
        self.assertEqual(event.ruleedition_set.latest("version").reason,"管理员修订规则")


    def test_seat_review_blocks_confirmation(self):
        from .models import SeatReview
        chief=User.objects.create_user("chief-check",is_staff=True)
        chief.groups.add(Group.objects.get(name="裁判长"))
        self.a.status="收分中"
        self.a.save()
        for n in range(1,6): Scorecard.objects.create(attempt=self.a,seat=n,values=["1","4","2"],operator=self.host)
        url=f"/attempt/{self.a.pk}/"
        self.client.force_login(chief)
        self.assertEqual(self.client.post(url,dict(op="flag",reason="复核纸单",seat=2)).status_code,302)
        self.assertEqual(self.client.post(url,dict(op="confirm",reason="复核")).status_code,403)
        self.client.force_login(self.host)
        self.assertEqual(self.client.post(url,dict(op="finish")).status_code,400)
        self.client.force_login(self.host)
        self.assertEqual(self.client.post(url,dict(op="resolve",issue=SeatReview.objects.get().pk)).status_code,302)
        self.client.force_login(chief)
        self.assertEqual(self.client.post(url,dict(op="confirm",reason="完成复核")).status_code,403)
        self.client.force_login(self.host)
        self.assertEqual(self.client.post(url,dict(op="finish")).status_code,302)

    def test_rerun_keeps_original_card_and_resets_active_seats(self):
        from .models import Record
        self.a.status="收分中"
        self.a.save()
        Scorecard.objects.create(attempt=self.a,seat=1,values=["1","3","2"],operator=self.host)
        response=self.client.post(f"/attempt/{self.a.pk}/",dict(op="rerun",reason="现场裁定重跳",revision=0))
        self.assertEqual(response.status_code,302)
        current=Attempt.objects.get(round=self.r,sequence=self.a.sequence)
        self.assertEqual(current.replaces_id,self.a.pk)
        self.assertFalse(current.scorecard_set.exists())
        self.assertEqual(current.replaces.scorecard_set.count(),1)
        self.assertTrue(Record.objects.filter(attempt=current,note__contains="现场裁定重跳").exists())
        self.assertEqual(self.client.post(f"/attempt/{self.a.pk}/",dict(op="DNF",reason="旧页")).status_code,409)

    def test_library_restore_requires_preview_and_keeps_independent_records(self):
        from .models import Record
        Scorecard.objects.create(attempt=self.a,seat=2,values=["1","3","2"],operator=self.host)
        Record.objects.create(attempt=self.a,operator=self.host,note="赛前核对")
        url="/library/export/"
        res=self.client.post(url,dict(selected=self.e.pk,password="验收档案"))
        self.assertEqual(res.status_code,200,res.content[:100])
        from django.core.files.uploadedfile import SimpleUploadedFile
        def upload(**fields):
            return self.client.post("/library/import/",{"backup":SimpleUploadedFile("test.aeb",res.content),"password":"验收档案",**fields})
        self.assertEqual(upload(password="错误").status_code,400)
        preview=upload().json()
        self.assertEqual(preview["events"],[self.e.title])
        self.assertEqual(Event.objects.count(),1)
        self.assertEqual(upload(op="restore",token="invalid").status_code,400)
        self.assertEqual(upload(op="restore",token=preview["token"]).status_code,200)
        copy=Event.objects.get(archived=True)
        attempt=Attempt.objects.get(round__event=copy,bib=self.a.bib)
        self.assertNotEqual(attempt.pk,self.a.pk)
        self.assertEqual(attempt.scorecard_set.get().values,["1","3","2"])
        self.assertEqual(attempt.record_set.get().note,"赛前核对")
        self.assertEqual(self.client.post(f"/attempt/{attempt.pk}/",dict(op="activate",reason="测试")).status_code,409)
        self.client.post(f"/library/{copy.pk}/archive/",dict(mode="open"))
        self.assertEqual(self.client.post(f"/attempt/{attempt.pk}/",dict(op="activate",reason="测试")).status_code,302)
        self.a.refresh_from_db()
        self.assertEqual(self.a.status,"就绪")

    def test_official_book_is_frozen_only_after_all_rounds(self):
        from pypdf import PdfReader
        from io import BytesIO
        address=f"/event/{self.e.pk}/book/"
        self.assertEqual(self.client.post(f"/round/{self.r.pk}/draw/",{"version":0}).status_code,302)
        self.assertEqual(self.client.post(address).status_code,409)
        self.assertEqual(self.client.post(f"/round/{self.r.pk}/startlist/").status_code,302)
        for op in ("activate","DNS","publish_next"):
            self.assertEqual(self.client.post(f"/attempt/{self.a.pk}/",dict(op=op,reason="整册验收")).status_code,302)
        response=self.client.post(address,{"signatures":"on"})
        self.assertEqual(response.status_code,302)
        first=self.client.get(response.url).content
        self.assertEqual(len(PdfReader(BytesIO(first)).pages),2)
        self.assertNotIn("赛事资料与规程", "".join(page.extract_text() for page in PdfReader(BytesIO(first)).pages))
        self.assertEqual(self.client.post(address,{"signatures":"on"}).url,response.url)
        self.e.venue="新版场地"
        self.e.save()
        self.assertNotEqual(self.client.post(address).url,response.url)
        self.assertEqual(self.client.get(response.url).content,first)

    def test_registration_has_no_qualification_review_even_for_old_event(self):
        from .models import Registration
        self.r.eligibility_required=True
        self.r.save()
        self.a.unit="雪队"
        self.a.save()
        path=f"/round/{self.r.pk}/entries/"
        data=dict(code="A01",name=self.a.name,unit=self.a.unit,bib=self.a.bib,seed=5)
        self.assertEqual(self.client.post(path+"new/",data).status_code,302)
        row=Registration.objects.get()
        self.assertEqual((row.seed,row.qualification,row.status),(5,None,"已确认"))
        self.assertEqual(self.client.post(path+"import/",dict(mode="qual")).status_code,400)
        self.assertEqual(self.client.post(f"/attempt/{self.a.pk}/",dict(op="activate")).status_code,302)

    def test_edit_looks_up_dd_without_reason_and_preserves_local_ramp_only(self):
        from decimal import Decimal
        from .models import Record
        self.r.group="女子成年组";self.r.save()
        url=f"/attempt/{self.a.pk}/"
        result=self.client.post(url,dict(op="edit",code="bdFdFdF",dd="1.0000",ramp="3",revision=self.a.revision))
        self.assertEqual(result.status_code,302)
        self.a.refresh_from_db()
        self.assertEqual((self.a.dd,self.a.dd_category,self.a.ramp),(Decimal("6.0155"),"F","3"))
        self.assertIn("6.0155",Record.objects.get(attempt=self.a).note)
        for form,expected in [
            (dict(code="custom",dd_mode="auto",dd="6.0155"),400),
            (dict(code="custom",dd_mode="manual",dd_for="custom",dd="3.1234"),302),
            (dict(code="custom"),302)]:
            self.assertEqual(self.client.post(url,dict(op="edit",ramp="2",**form)).status_code,expected)
        self.a.refresh_from_db()
        self.assertEqual(self.a.dd,Decimal("3.1234"))
        self.r.dd_table="fis20230623";self.r.save()
        self.assertEqual(self.client.post(url,dict(op="edit",code="bFdFdF",dd_mode="manual",dd_for="bFdFdF",dd="1",ramp="3")).status_code,302)
        self.a.refresh_from_db()
        self.assertEqual(self.a.dd,Decimal("1.0000"))
