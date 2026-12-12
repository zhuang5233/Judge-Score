from io import BytesIO

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from openpyxl import load_workbook

from .models import Attempt, Event, Meeting, Registration, Round
from .registration import entries, member_key
from .teams import COLUMNS, roster_for


class AthleteManagementTests(TestCase):
    def setUp(self):
        self.admin=User.objects.create_superuser("roster-admin")
        self.client.force_login(self.admin)
        meet=Meeting.objects.create(title="冬季赛")
        self.event=Event.objects.create(meeting=meet,date="2026-12-04",title="个人赛")
        self.r=self.stage(self.event,"AE","女子青年")
        self.final=Round.objects.create(event=self.event,discipline="AE",group=self.r.group,name="决赛",basis="测试",quota=0)
        self.r.next_phase="决赛"
        self.r.save()

    def stage(self,event,kind,group):
        return Round.objects.create(event=event,discipline=kind,name="预赛",group=group,basis="测试",quota=1)

    def post(self,r,path,data):
        return self.client.post(f"/round/{r.pk}/"+path,data)

    def upload(self,r,header,rows):
        file=SimpleUploadedFile("名单.csv",("\n".join([",".join(header),*rows])).encode())
        self.assertContains(self.post(r,"entries/import/",dict(file=file)),"确认整批导入")
        response=self.post(r,"entries/import/",dict(confirm=1))
        self.assertEqual(response.status_code,302,response.content)

    def test_edit_assign_remove_never_cross_groups_or_events(self):
        other=self.stage(self.event,"AE","男子青年")
        third=self.stage(Event.objects.create(meeting=self.event.meeting,date=self.event.date,title="第二场"),"AE",self.r.group)
        for r in (self.r,other,third):
            self.upload(r,["编号","姓名","单位","号码布"],["A,同名,雪队,20","B,同名,乙队,"])
        row=entries(self.final).get(code="A")
        self.assertEqual(self.post(other,f"entries/{row.pk}/delete/",dict(revision=row.revision)).status_code,404)
        self.assertEqual(self.post(self.final,f"entries/{row.pk}/",dict(revision=row.revision,code=row.code,name="新姓名",unit="新单位",bib="21")).status_code,302)
        self.assertEqual(self.post(self.final,"assign/",dict(first=21)).status_code,302)
        self.assertEqual(entries(self.r).get(code="B").bib,"22")
        self.assertFalse(Attempt.objects.filter(round=self.final).exists())
        a=Attempt.objects.get(registration=row)
        self.assertEqual((a.name,a.unit,a.bib),("新姓名","新单位","21"))
        row.refresh_from_db()
        self.assertEqual(self.post(self.r,f"entries/{row.pk}/delete/",dict(revision=row.revision)).status_code,302)
        self.assertFalse(entries(self.final).filter(code="A").exists())
        self.assertFalse(Attempt.objects.filter(pk=a.pk).exists())
        for r in (other,third):
            self.assertEqual((entries(r).get(code="A").name,entries(r).get(code="B").bib),("同名",""))

    def test_template_roundtrip_scope_and_history(self):
        response=self.client.get(f"/round/{self.r.pk}/entries/template/")
        wb=load_workbook(BytesIO(response.content))
        wb.active.append(["001","李雪","雪队","女","007"])
        buf=BytesIO()
        wb.save(buf)
        def preview(r): return self.post(r,"entries/import/",dict(file=SimpleUploadedFile("模板.xlsx",buf.getvalue())))
        male=self.stage(self.event,"AE","男子青年")
        self.assertContains(preview(male),"模板属于其他小项",status_code=400)
        self.assertContains(preview(self.final),"确认整批导入")
        self.assertEqual(self.post(self.final,"entries/import/",dict(confirm=1)).status_code,302)
        row=entries(self.r).get(code="001")
        a=Attempt.objects.get(round=self.r,registration=row)
        self.assertEqual(a.bib,"007")
        a.status="已公布"
        a.save()
        self.assertEqual(self.post(self.r,f"entries/{row.pk}/delete/",dict(revision=row.revision)).status_code,302)
        self.assertFalse(entries(self.r).exists())
        self.assertEqual(Attempt.objects.get(pk=a.pk).status,"已公布")

    def test_pairs_members_and_mixed_bibs(self):
        for kind in ("AES","AET"):
            event=Event.objects.create(meeting=self.event.meeting,date=self.event.date,title=kind,kind=kind)
            r=self.stage(event,kind,"女子青年" if kind=="AES" else "混合青年")
            slots=["左","右"] if kind=="AES" else ["1","2","3"]
            rows=[f"09,雪队,{slot},A{i},,甲{i},{'男' if kind=='AET' and i==2 else '女'},雪队" for i,slot in enumerate(slots)]
            self.upload(r,COLUMNS,rows)
            self.assertEqual(self.post(r,"assign/",dict(first=11)).status_code,302)
            self.assertEqual([m["bib"] for m in roster_for(r).members],["11","12","13"][:len(slots)])
            self.assertEqual(Attempt.objects.filter(round=r).count(),1 if kind=="AES" else 3)
            roster=roster_for(r)
            m=dict(roster.members[0],name="更名")
            route=f'members/{member_key(r,m["athlete"])}/'
            self.assertEqual(self.post(r,route,dict(m,revision=roster.version)).status_code,302)
            self.assertTrue(Attempt.objects.filter(round=r,name__contains="更名").exists())
            self.assertEqual(self.post(r,route+"delete/",dict(revision=roster.version+1)).status_code,302)
            self.assertEqual(len(roster_for(r).members),len(slots)-1)
            self.assertEqual(Attempt.objects.filter(round=r).count(),0 if kind=="AES" else 2)
