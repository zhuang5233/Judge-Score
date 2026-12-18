from django.test import TestCase
from django.contrib.auth.models import User
from .models import Meeting, Event, Round, Registration, TeamRoster, Official, Attempt, OnlineEntry
from .online_entries import payload,team_proposal
from .report_center import metadata


class DirectoryTests(TestCase):
    def setUp(self):
        self.user=User.objects.create_superuser("pool-admin")
        self.client.force_login(self.user)
        self.m=Meeting.objects.create(title="冬季公开赛")
        self.url=f"/meet/{self.m.pk}/pool/"

    def post(self,op,status=302,**data):
        self.m.refresh_from_db()
        response=self.client.post(self.url,dict(op=op,revision=self.m.revision,**data))
        self.assertEqual(response.status_code,status,response.content[:250])
        self.m.refresh_from_db()

    def stage(self,kind="AE",group="男子甲组"):
        e=Event.objects.create(meeting=self.m,kind=kind,title=kind,date="2026-12-17")
        return Round.objects.create(event=e,discipline=kind,group=group,name="决赛",quota=0)

    def seed(self):
        self.post("group",name="甲组")
        for name,sex,unit in [("一","男","吉林"),("二","男","吉林"),("三","女","辽宁")]:
            self.post("person",name=name,sex=sex,unit=unit,age="甲组")
        return sorted(self.m.athletes,key=lambda k:self.m.athletes[k]["name"]=="三")

    def test_pool_before_events(self):
        keys=self.seed()
        self.post("person",400,name="四",sex="男",unit="吉林",age="其他")
        self.post("number",first="10")
        self.assertCountEqual([(p["sex"],p["bib"]) for p in self.m.athletes.values()],
                              [("男","10"),("男","11"),("女","10")])
        r=self.stage()
        self.post("join",400,stage=r.pk,keys=keys)
        self.assertFalse(Registration.objects.exists())
        self.post("join",stage=r.pk,keys=keys[:2])
        self.post("group",old="甲组",name="公开")
        r.refresh_from_db()
        self.assertEqual(r.group,"男子公开")
        self.assertEqual(Registration.objects.filter(group=r.group).count(),2)
        self.post("delete",400,keys=keys)
        self.post("leave",stage=r.pk,keys=keys[:1])
        self.assertEqual(len(self.m.athletes),3)
        self.assertEqual(Registration.objects.filter(removed=False).count(),1)

    def test_cloud_team_without_personal_bib(self):
        keys=self.seed()
        r=self.stage("AET","混合甲组")
        entry=OnlineEntry.objects.create(event=r.event,operator=self.user,enabled=True,grants={"吉林":"a","辽宁":"b"})
        choices=payload(entry,True)["rosters"][str(r.pk)]["candidates"]
        self.assertEqual(len(choices),3)
        data={str(i):p["id"] for i,p in enumerate(choices,1)}
        team_proposal(entry,r,"吉林",dict(data,op="propose",id="x",team_name="2"))
        self.assertFalse(TeamRoster.objects.exists())
        team_proposal(entry,r,"辽宁",dict(op="accept",proposal="x"))
        team_proposal(entry,r,"吉林",dict(op="confirm",proposal="x"))
        self.assertEqual({m["bib"] for m in TeamRoster.objects.get().members},{""})
        self.post("renumber",stage=r.pk,first=7)
        self.assertEqual(set(Attempt.objects.values_list("bib",flat=True)),{"7-1","7-2","7-3"})
        self.assertTrue(all(not p["bib"] for p in self.m.athletes.values()))

    def mixed_entry(self):
        self.seed()
        for name,sex,unit in [("四","女","吉林"),("五","男","吉林"),("六","男","辽宁")]:
            self.post("person",name=name,sex=sex,unit=unit,age="甲组")
        r=self.stage("AET","混合甲组")
        entry=OnlineEntry.objects.create(event=r.event,operator=self.user,enabled=True,grants={"吉林":"a","辽宁":"b"})
        choices=payload(entry,True)["rosters"][str(r.pk)]["candidates"]
        ids={p["name"]:p["id"] for p in choices}
        return r,entry,lambda names:{str(i):ids[name] for i,name in enumerate(names,1)}

    def test_two_joint_teams_reverse_order(self):
        r,entry,pick=self.mixed_entry()
        for number,names in [("2","一二三"),("1","四五六")]:
            team_proposal(entry,r,"吉林",dict(pick(names),op="propose",id=number,team_name=number))
            team_proposal(entry,r,"辽宁",dict(op="accept",proposal=number))
            team_proposal(entry,r,"吉林",dict(op="confirm",proposal=number))
        self.assertFalse(Attempt.objects.exists())
        self.assertEqual(Registration.objects.filter(bib="").count(),6)
        self.post("renumber",stage=r.pk,first=9)
        self.assertEqual(Attempt.objects.get(name="一").bib,"10-1")
        self.assertEqual(Attempt.objects.get(name="四").bib,"9-1")
        self.assertEqual({m["team_name"] for m in payload(entry,True)["rosters"][str(r.pk)]["members"]},{"1","2"})

    def test_two_local_teams_use_team_bibs_from_assign(self):
        r,entry,_=self.mixed_entry()
        people=self.m.athletes
        for p in people.values():
            p["unit"]="吉林"
        self.m.athletes=people
        self.m.save()
        entry.event.meeting=self.m
        def submit(number,names):
            candidates=payload(entry,True)["rosters"][str(r.pk)]["candidates"]
            ids={p["name"]:p["id"] for p in candidates}
            team_proposal(entry,r,"吉林",dict({str(i):ids[n] for i,n in enumerate(names,1)},op="propose",id=number,team_name=number))
        submit("2","一二三")
        with self.assertRaisesRegex(ValueError,"队名"):
            submit("2","四五六")
        submit("1","四五六")
        self.assertFalse(Attempt.objects.exists())
        self.assertEqual(self.client.post(f"/round/{r.pk}/assign/",dict(first=5)).status_code,302)
        self.assertEqual(Attempt.objects.get(name="四").bib,"5-1")
        self.assertEqual(Attempt.objects.get(name="一").bib,"6-1")

    def test_team_name_required_reserved_and_released(self):
        r,entry,pick=self.mixed_entry()
        x=dict(pick("一二三"),op="propose",id="x")
        for invalid in ("","  ","甲"*101):
            with self.assertRaisesRegex(ValueError,"队名"):
                team_proposal(entry,r,"吉林",dict(x,team_name=invalid))
        team_proposal(entry,r,"吉林",dict(x,team_name="1"))
        y=dict(pick("四五六"),op="propose",id="y",team_name="1")
        with self.assertRaisesRegex(ValueError,"队名"):
            team_proposal(entry,r,"吉林",y)
        with self.assertRaisesRegex(ValueError,"队名"):
            team_proposal(entry,r,"辽宁",y)
        team_proposal(entry,r,"吉林",dict(op="cancel",proposal="x"))
        team_proposal(entry,r,"吉林",y)
        self.assertEqual(entry.proposals["y"]["team_name"],"1")

    def test_admin_team_name(self):
        a,b,c=self.seed()
        r=self.stage("AET","混合甲组")
        team=dict(stage=r.pk,owner="吉林",number="",**{"1":a,"2":b,"3":c})
        self.post("team",400,**team)
        self.post("team",team_name="吉林长春联队",**team)
        members=TeamRoster.objects.get().members
        self.assertEqual({m["team_name"] for m in members},{"吉林长春联队"})
        self.assertTrue(all(not m["bib"] for m in members))

    def test_pair_and_staff(self):
        a,b,c=self.seed()
        r=self.stage("AES")
        self.post("team",400,stage=r.pk,owner="吉林",左=a,右=c)
        self.post("team",stage=r.pk,owner="吉林",左=a,右=b)
        self.assertEqual([m["bib"] for m in TeamRoster.objects.get().members],["1-1","1-2"])
        self.post("team",stage=r.pk,owner="吉林",team="1",左=b,右=a)
        self.assertEqual(TeamRoster.objects.get().members[0]["athlete"],b)
        j=Official.objects.create(event=r.event,position="评分裁判",name="王",unit="吉林",category="评分裁判")
        self.post("panel",stage=r.pk,J1=j.pk)
        self.assertEqual(metadata(r)["officials"][0]["position"],"J1")

    def test_directory_template_and_numbers(self):
        from io import BytesIO
        from openpyxl import load_workbook
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.post("group",name="少年甲")
        workbook=load_workbook(BytesIO(self.client.get(self.url+"template/").content))
        self.assertEqual([c.value for c in workbook.active[1]],["号码布","姓名","性别","出生年份","单位","组别"])
        workbook.active.append(["01","甲","女",2008,"长春","少年甲"])
        workbook.active.append(["01","乙","男",2008,"长春","少年甲"])
        def upload():
            data=BytesIO()
            workbook.save(data)
            return SimpleUploadedFile("本届.xlsx",data.getvalue())
        self.post("upload",file=upload())
        self.post("upload",file=upload())
        self.assertEqual(len(self.m.athletes),2)
        self.post("person",400,bib="1",name="乙",sex="男",unit="乙队")
        workbook.active.append(["1","丙","女",2008,"长春","少年甲"])
        self.post("upload",400,file=upload())
        workbook.active.delete_rows(4)
        workbook.active.append(["02","乙","女",2008,"长春","少年甲"])
        workbook.active.append(["03","丙","女",2008,"长春","乙组"])
        self.post("upload",400,file=upload())
        self.assertEqual(len(self.m.athletes),2)

    def test_cross_event_and_reserve_replacement(self):
        a,b,c=self.seed()
        self.post("person",name="替补甲",sex="男",unit="吉林",age="甲组")
        d=next(key for key,p in self.m.athletes.items() if p["name"]=="替补甲")
        r=self.stage("AET","混合甲组")
        other=self.stage()
        self.post("number",first=1)
        self.post("join",stage=other.pk,keys=[a])
        self.post("team",stage=r.pk,owner="吉林",team_name="吉林联队",**{"1":a,"2":b,"3":c,"男替补":d})
        self.post("team",stage=r.pk,owner="吉林",team=1,**{"1":d,"2":b,"3":c,"男替补":a})
        self.assertEqual(Attempt.objects.get(round=r,bib="1-1").name,"替补甲")
        self.post("person",key=a,name="改名",unit="吉林",sex="男",age="甲组",bib="91")
        self.assertEqual(Attempt.objects.get(round=other).bib,"91")
        self.assertEqual(Attempt.objects.get(round=r,bib="1-1").name,"替补甲")
        self.post("remove_team",stage=r.pk,team=1)
        self.assertFalse(Attempt.objects.filter(round=r).exists())
        self.assertEqual(len(self.m.athletes),4)

    def test_pair_number_keeps_declaration(self):
        from .models import Declaration
        a,b,c=self.seed()
        r=self.stage("AES")
        self.post("team",stage=r.pk,owner="吉林",左=a,右=b)
        row=Registration.objects.get()
        from .declarations import save_declaration
        save_declaration(row,r,1,dict(code="bFF",ramp="2",right_ramp="3"),self.user)
        before=Attempt.objects.get()
        self.post("renumber",stage=r.pk,first=5)
        row.refresh_from_db()
        self.assertEqual(Declaration.objects.get(registration=row).code,"bFF")
        self.assertEqual((row.bib,row.code),("5","5"))
        self.assertEqual(Attempt.objects.get().pk,before.pk)
        self.assertEqual([m["bib"] for m in TeamRoster.objects.get().members],["5-1","5-2"])

    def test_archived_and_foreign_scopes(self):
        a,b,c=self.seed()
        r=self.stage()
        r.event.archived=True
        r.event.save()
        self.post("join",404,keys=[a],stage=r.pk)
        r.event.archived=False
        r.event.meeting=Meeting.objects.create(title="不同赛事")
        r.event.save()
        self.post("join",404,keys=[a],stage=r.pk)
        self.assertFalse(Registration.objects.exists())

    def test_group_delete_transfers_links_and_panel_copy(self):
        a,b,c=self.seed()
        r=self.stage()
        second=self.stage()
        for stage in (r,second):
            Official.objects.create(event=stage.event,position="裁判员",category="评分裁判",name="甲",unit="北队")
        self.post("panel",stage=r.pk,J2=r.event.official_set.get().pk)
        self.post("panel",stage=second.pk,source=r.pk)
        self.assertEqual(metadata(second)["officials"][0]["position"],"J2")
        self.post("join",keys=[a],stage=r.pk)
        self.post("group",name="青年A")
        self.post("drop",old="甲组",name="青年A")
        self.assertEqual(Registration.objects.get().group,"男子青年A")
        self.assertEqual(self.m.athletes[a]["age"],"青年A")

    def test_enforce_group_in_individual_and_team(self):
        a,b,c=self.seed()
        self.post("group",name="乙组")
        self.post("join",400,stage=self.stage(group="男子乙组").pk,keys=[a])
        self.post("team",400,stage=self.stage("AES","男子乙组").pk,owner="吉林",左=a,右=b)
        self.post("join",stage=self.stage(group="男子").pk,keys=[a])
        self.assertEqual(Registration.objects.count(),1)

    def test_preserve_terminal_name_after_reassign(self):
        from .models import Device
        r=self.stage()
        account=User.objects.create(username="terminal",first_name="旧裁判")
        Device.objects.create(event=r.event,position="J1",account=account)
        j=Official.objects.create(event=r.event,position="评分裁判",name="新裁判",category="评分裁判")
        self.post("panel",stage=r.pk,J1=j.pk)
        account.refresh_from_db()
        self.assertEqual(account.first_name,"旧裁判")
        self.assertContains(self.client.get(f"/?page=devices&round={r.pk}"),"新裁判")

    def test_legacy_links_and_event_audit(self):
        from django.contrib.admin.models import LogEntry
        r=self.stage()
        row=Registration.objects.create(event=r.event,discipline="AE",group=r.group,code="original",
                                        bib="08",name="原姓名",sex="男",unit="甲队",status="已确认")
        response=self.client.get(self.url)
        uid=response.context["people"][0]["uid"]
        self.assertIsNone(Meeting.objects.get(pk=self.m.pk).athletes)
        self.post("person",key=uid,bib="08",name="新姓名",sex="男",unit="甲队",age="甲组")
        row.refresh_from_db()
        self.assertEqual((row.name,row.code,row.pool_key),("新姓名","original",uid))
        self.assertTrue(LogEntry.objects.filter(user=self.user,object_id=str(self.m.pk)).exists())

    def test_bib_edit_and_join_independent_by_sex(self):
        for sex in ("男","女"):
            self.post("person",sex=sex,name="同名",unit="甲队",bib="01")
        people={p["sex"]:k for k,p in self.m.athletes.items()}
        stages={sex:self.stage(group=sex+"子") for sex in people}
        for sex,key in people.items():
            self.post("join",stage=stages[sex].pk,keys=[key])
        self.post("person",400,key=people["女"],sex="男",name="改名",unit="甲队",bib="1")
        self.post("person",key=people["女"],sex="女",name="改名",unit="甲队",bib="01")
        self.assertEqual(Attempt.objects.get(round=stages["男"]).name,"同名")
        self.assertEqual(Attempt.objects.get(round=stages["女"]).name,"改名")
        self.assertEqual(Attempt.objects.filter(bib="01").count(),2)

    def test_number_selected_skips_only_same_sex_bibs(self):
        self.post("person",name="甲",unit="一队",sex="男",bib="01")
        self.post("person",name="乙",unit="一队",sex="女",bib="02")
        for name,sex in [("丙","男"),("丁","女"),("戊","男")]:
            self.post("person",name=name,unit="一队",sex=sex)
        keys=[k for k,p in self.m.athletes.items() if p["name"] in ("丙","丁")]
        self.post("number",keys=keys,first="1")
        self.assertEqual({p["name"]:p["bib"] for p in self.m.athletes.values()},
                         {"甲":"01","乙":"02","丙":"2","丁":"1","戊":""})

    def test_team_draw(self):
        from unittest.mock import patch
        from .declarations import save_declaration
        r,entry,pick=self.mixed_entry()
        for number,names in [('1','二三一'),('2','五六四')]:
            team_proposal(entry,r,'吉林',dict(pick(names),op='propose',id=number,team_name='吉林长春联队'+number))
            team_proposal(entry,r,'辽宁',dict(op='accept',proposal=number))
            team_proposal(entry,r,'吉林',dict(op='confirm',proposal=number))
        row=Registration.objects.get(name='二')
        save_declaration(row,r,1,dict(code='bFF',ramp='3'),self.user)
        self.assertFalse(Attempt.objects.exists())
        url=f'/round/{r.pk}/draw/'
        with patch('secrets.SystemRandom.shuffle',side_effect=lambda order:order.reverse()):
            response=self.client.post(url,dict(version=0,one_click=1))
            self.assertEqual(response.status_code,302,response.content[:200])
        self.assertEqual(list(Attempt.objects.order_by('sequence').values_list('name','bib')),
                         list(zip('五六四二三一',['1-1','1-2','1-3','2-1','2-2','2-3'])))
        self.assertEqual({m['team_name'] for m in TeamRoster.objects.get().members},{'吉林长春联队1','吉林长春联队2'})
        a=Attempt.objects.get(registration=row)
        self.assertEqual((a.code,a.ramp,a.bib),('bFF','3','2-1'))
        self.assertEqual(self.client.post(url,dict(version=0)).status_code,409)
        self.assertEqual(self.client.post(url,dict(version=1,ordered='2 1')).status_code,302)
        a.refresh_from_db()
        self.assertEqual((a.code,a.ramp,a.bib),('bFF','3','1-1'))
        self.assertEqual(list(Attempt.objects.order_by('sequence').values_list('name',flat=True)),list('二三一五六四'))

    def test_pair_draw(self):
        from .declarations import save_declaration
        a,b,_=self.seed()
        for name in ('四','五'):
            self.post("person",name=name,sex="男",unit="吉林",age="甲组")
        r=self.stage("AES")
        self.post("team",stage=r.pk,owner="吉林",number="",左=a,右=b)
        entry=OnlineEntry.objects.create(event=r.event,operator=self.user,enabled=True,grants={"吉林":"a"})
        choices=payload(entry,True)["rosters"][str(r.pk)]["candidates"]
        ids={p["name"]:p["id"] for p in choices}
        team_proposal(entry,r,"吉林",dict(op="propose",左=ids["五"],右=ids["四"]))
        self.assertFalse(Registration.objects.exclude(bib="").exists())
        first,row=Registration.objects.order_by("pk")
        save_declaration(row,r,1,dict(code="bFF",ramp="2",right_ramp="3"),self.user)
        response=self.client.post(f'/round/{r.pk}/draw/',dict(version=0,ordered=f'{row.code} {first.code}'))
        self.assertEqual(response.status_code,302,response.content[:200])
        self.assertEqual(list(Attempt.objects.order_by('sequence').values_list('bib',flat=True)),['1','2'])
        self.assertEqual([(m['name'],m['bib']) for m in TeamRoster.objects.get().members if m['team']=='1'],[('五','1-1'),('四','1-2')])
        attempt=Attempt.objects.get(registration=row)
        self.assertEqual((attempt.bib,attempt.ramp,attempt.right_ramp),('1','2','3'))
        self.assertEqual(self.client.post(f'/round/{r.pk}/draw/',dict(version=1,ordered='2 1')).status_code,302)
        attempt.refresh_from_db()
        self.assertEqual((attempt.bib,attempt.ramp,attempt.right_ramp),('2','2','3'))
