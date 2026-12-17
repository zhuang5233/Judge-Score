from io import BytesIO

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from openpyxl import load_workbook

from .models import Attempt, Event, Meeting, Registration, Round, TeamRoster


class MeetingAthletesTests(TestCase):
    def setUp(self):
        self.client.force_login(User.objects.create_superuser("athlete-admin"))
        self.meet = Meeting.objects.create(title="冬季赛")
        self.stages = []
        for kind, title, group in [("AE","单人","女子成年组"),("AES","双人","女子成年组"),("AET","团体","混合成年组")]:
            event = Event.objects.create(meeting=self.meet, date="2026-12-03", title=title, kind=kind)
            self.stages.append(Round.objects.create(event=event, discipline=kind, group=group, name="决赛", quota=0))
        self.url = f"/round/{self.stages[0].pk}/athletes/"
        self.page = f"/?page=entries&round={self.stages[0].pk}"
        self.rows = [
            ["陈雪","甲队","女",2001,"01","成年组","是","8","左","3","1","甲队"],
            ["张雨","甲队","女",2002,"02","成年","是","8","右","3","2","甲队"],
            ["林天","乙队","男",2000,"03",None,None,None,None,"3","3","甲队"],
        ]

    def upload(self, rows):
        response = self.client.get(self.url+"template/")
        self.assertEqual(response.status_code,200)
        book = load_workbook(BytesIO(response.content))
        for row in rows:
            book.active.append(row)
        data = BytesIO()
        book.save(data)
        return self.client.post(self.url, {"file":SimpleUploadedFile("报名.xlsx",data.getvalue())})

    def test_invalid_batch_rolls_back(self):
        self.rows[2][6] = "是"
        self.assertContains(self.upload(self.rows),"性别",status_code=400)
        self.assertFalse(Registration.objects.exists())
        self.assertFalse(TeamRoster.objects.exists())

    def test_import_edit_and_repeat(self):
        self.assertEqual(self.upload(self.rows).status_code,302)
        self.assertEqual(self.upload(self.rows).status_code,302)
        self.assertEqual(Registration.objects.count(),6)
        people = self.client.get(self.page).context["people"]
        self.assertEqual(len(people),3)
        person = next(p for p in people if p["name"]=="陈雪")
        self.assertEqual(len(person["items"]),3)
        ids = set(Attempt.objects.values_list("pk",flat=True))
        self.assertTrue(ids)
        data = dict(person=person["key"],name="陈冰",unit="甲队",sex="女",birth_year=2003)
        self.assertEqual(self.client.post(self.url,data).status_code,302)
        self.assertEqual(self.client.post(self.url,data).status_code,400)
        self.assertEqual(Registration.objects.filter(name="陈冰").count(),2)
        self.assertTrue(Registration.objects.filter(name="陈冰、张雨").exists())
        self.assertFalse(Attempt.objects.filter(name__contains="陈雪").exists())
        self.assertEqual(ids,set(Attempt.objects.values_list("pk",flat=True)))

    def test_duplicate_and_incomplete_pair(self):
        self.assertEqual(self.upload(self.rows[:1]).status_code,400)
        self.assertEqual(self.upload(self.rows+self.rows[:1]).status_code,400)
        self.assertFalse(Registration.objects.exists())

    def test_namesakes_separate_and_only_one_updated(self):
        self.assertEqual(self.upload([["甲","北队","女",2000,"10",None,"是"],["甲","北队","女",2000,"11",None,"是"]]).status_code,302)
        people = self.client.get(self.page).context["people"]
        self.assertEqual(len(people),2)
        data = dict(person=people[0]["key"],name="小甲",unit="北队",sex="女",birth_year=2000)
        self.assertEqual(self.client.post(self.url,data).status_code,302)
        self.assertEqual(Registration.objects.filter(name="甲").count(),1)

    def test_different_meeting_and_stale_template(self):
        book = self.client.get(self.url+"template/").content
        Round.objects.create(event=self.stages[0].event,discipline="AE",group="女子青年组",name="预赛",quota=1)
        self.assertContains(self.client.post(self.url,{"file":SimpleUploadedFile("报名.xlsx",book)}),"最新模板",status_code=400)
        other = Meeting.objects.create(title="冬季赛")
        event = Event.objects.create(meeting=other, date="2026-12-03", title="单人", kind="AE")
        stage = Round.objects.create(event=event,discipline="AE",group="女子成年组",name="决赛",quota=0)
        self.assertEqual(self.client.post(f"/round/{stage.pk}/athletes/",{"file":SimpleUploadedFile("报名.xlsx",book)}).status_code,400)
        self.assertFalse(Registration.objects.exists())

    def test_no_bibs_and_multiple_rounds(self):
        Round.objects.create(event=self.stages[0].event,discipline="AE",group="女子成年组",name="预赛",quota=1)
        for row in self.rows:
            row[4] = None
        self.assertEqual(self.upload(self.rows).status_code,302)
        self.assertEqual(len(self.client.get(self.page).context["people"]),3)
        self.assertEqual(Registration.objects.filter(discipline="AE").count(),2)

    def test_age_bands_and_combined_filter(self):
        event = self.stages[0].event
        for name in ("女子U14组","女子U19","女子青年组","女子"):
            Round.objects.create(event=event,discipline="AE",group=name,name="决赛",quota=0)
        response = self.client.get(self.url+"template/")
        sheet = load_workbook(BytesIO(response.content)).active
        self.assertEqual(sheet["F1"].value,"组别")
        self.assertContains(self.upload([["小雪","北队","女",2015,"12","U19",None,"是"]]),"组别不符",status_code=400)
        self.assertFalse(Registration.objects.exists())
        self.assertEqual(self.upload([["小雪","北队","女",2015,"12",None,None,"是",None,None,"是"],
                                      ["小雨","北队","女",2010,"13","U19",None,None,"是"]]).status_code,302)
        result = self.client.get(self.page+"&age=U14")
        self.assertEqual([p["name"] for p in result.context["people"]],["小雪"])
        self.assertContains(result,"U14、不设组别")
        self.assertContains(result,"青年组")
        self.assertFalse(self.client.get(self.page+"&age=U14&item="+str(event.round_set.get(group="女子").pk)).context["people"])
