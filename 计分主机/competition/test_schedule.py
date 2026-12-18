from django.contrib.auth.models import User
from django.test import TestCase

from .models import Attempt, Bulletin, Event, Round
from .ranking import check_qualification_sources, skipped_qualifier
from .reports import freeze


class QualificationScheduleTests(TestCase):
    def setUp(self):
        self.host = User.objects.create_superuser("schedule")
        self.client.force_login(self.host)
        self.event = Event.objects.create(title="联测", venue="测试场", date="2026-12-03", end_date="2026-12-05")

    def phase(self, name, quota=0, target="", **options):
        return Round.objects.create(event=self.event, group="男子青年组", discipline="AE", name=name,
                                    quota=quota, next_phase=target, basis="测试规程", **options)

    def entries(self, phase, count):
        for i in range(1, count + 1):
            Attempt.objects.create(round=phase, bib=str(i), name=f"选手{i}", sequence=i,
                                   dd=3, code="A", ramp="1")

    def publish(self, phase, points):
        for a in Attempt.objects.filter(round=phase):
            a.status = "已公布"
            a.score = points[int(a.bib)]
            a.save()
        return freeze(a, self.host)

    def advance(self, source, target, **fields):
        return self.client.post(f"/round/{source.pk}/advance/", {"target": target.pk, **fields})

    def bibs(self, phase):
        return set(map(int, Attempt.objects.filter(round=phase).values_list("bib", flat=True)))

    def exercise_separate(self, repeat):
        q1 = self.phase("预一", 6, "决一", repechage="预二", repeat_qualified=repeat)
        q2 = self.phase("预二", 6, "决一")
        f1 = self.phase("决一", 6, "决二")
        f2 = self.phase("决二")
        self.entries(q1, 14)
        self.publish(q1, {i:100-i for i in range(1, 15)})
        self.assertEqual(self.advance(q1, f1).status_code, 302)
        self.assertEqual(self.bibs(f1), set(range(1, 7)))
        with self.assertRaises(ValueError): check_qualification_sources(f1)
        self.assertEqual(self.bibs(q2), set(range(1 if repeat else 7, 15)))
        self.publish(q2, {i:100-i for i in range(1, 15)})
        self.assertEqual(self.advance(q2, f1).status_code, 302)
        self.assertEqual(self.bibs(f1), set(range(1, 13)))
        self.assertEqual(Attempt.objects.filter(round=f1).count(), 12)
        check_qualification_sources(f1)
        self.publish(f1, {i:i for i in range(1, 13)})
        self.assertEqual(self.advance(f1, f2).status_code, 302)
        self.assertEqual(self.bibs(f2), set(range(7, 13)))
        final = self.publish(f2, {i:i for i in range(7, 13)})
        self.assertEqual(len(final.content["overall"]), 14)

    def test_separate_qualifiers(self):
        self.exercise_separate(False)

    def test_full_field_does_not_take_two_places(self):
        self.exercise_separate(True)

    def test_cumulative(self):
        q1 = self.phase("预赛第1轮", target="预赛第2轮", all_advance=True)
        q2 = self.phase("预赛第2轮", 1, "决赛", carry_score=True)
        final = self.phase("决赛")
        self.entries(q1, 3)
        self.publish(q1, {1:45, 2:25, 3:9})
        self.assertEqual(self.advance(q1, q2).status_code, 302)
        bulletin = self.publish(q2, {1:26, 2:34, 3:47})
        standings = bulletin.content["standings"]
        self.assertEqual([(r["bib"],float(r["score"])) for r in standings], [("1",71),("2",59),("3",56)])
        from .report_center import document
        start = document(q2, "start")["start_athletes"]
        self.assertEqual(len(start), 3)
        self.assertTrue(all([row["round_label"] for row in person["rounds"]] == ["预赛第1轮","预赛第2轮"] for person in start))
        results = document(q2, "results")
        self.assertEqual(results["result_phase"], "预赛")
        first = results["groups"][0]["entries"][0]
        self.assertEqual(len(first["people"]), 1)
        self.assertEqual([row["score"] for row in first["people"][0]["rounds"]], ["45.00","26.00"])
        self.assertEqual([row["round_label"] for row in first["people"][0]["rounds"]], ["第一轮","第二轮"])
        self.assertEqual(first["score"], "71.00")
        self.assertEqual(results["total_label"], "总分（相加）")
        self.assertEqual(self.advance(q2, final).status_code, 302)
        self.assertEqual(self.bibs(final), {1})
        self.assertEqual(float(self.publish(final, {1:50}).content["standings"][0]["score"]), 50)

    def test_no_remaining_competitors(self):
        q1 = self.phase("预一", 6, "决赛", repechage="预二")
        q2 = self.phase("预二", 6, "决赛")
        final = self.phase("决赛")
        self.entries(q1, 4)
        self.publish(q1, {i:i for i in range(1, 5)})
        self.assertEqual(self.advance(q1, final).status_code, 302)
        self.assertTrue(skipped_qualifier(q2))
        check_qualification_sources(final)
        self.assertEqual(self.bibs(final), {1, 2, 3, 4})

    def legacy_correction(self):
        source=self.phase("预赛",1,"决赛",phase="完赛")
        target=self.phase("决赛")
        self.entries(source,2)
        self.publish(source,{1:60,2:80})
        edited=Attempt.objects.get(round=source,bib="1")
        edited.status="已确认"
        edited.outcome="已确认"
        edited.score=90
        edited.save()
        return source,target,edited

    def test_advance_refreshes_previously_published_legacy_correction(self):
        source,target,edited=self.legacy_correction()
        self.assertEqual(self.advance(source,target).status_code,302)
        edited.refresh_from_db()
        self.assertEqual(edited.status,"已公布")
        self.assertEqual(self.bibs(target),{1})
        latest=Bulletin.objects.filter(round=source).latest("version")
        self.assertEqual(latest.content["rows"][0]["score"],"90.00")
        self.assertTrue(latest.content["complete"])
        self.assertEqual(Bulletin.objects.get(round=source,version=1).content["rows"][0]["score"],"60.00")

    def test_advance_does_not_publish_an_unfinished_round(self):
        source,target,edited=self.legacy_correction()
        Attempt.objects.create(round=source,sequence=3,bib="3",name="未完成",dd=3,code="A",ramp="1")
        self.assertEqual(self.advance(source,target).status_code,400)
        edited.refresh_from_db()
        self.assertEqual(edited.status,"已确认")
        self.assertEqual(Bulletin.objects.filter(round=source).count(),1)
        self.assertFalse(Attempt.objects.filter(round=target).exists())

    def test_advance_does_not_publish_a_withdrawn_result(self):
        source,target,edited=self.legacy_correction()
        edited.outcome=""
        edited.save()
        freeze(edited,self.host,withdrawn=True)
        self.assertEqual(self.advance(source,target).status_code,400)
        self.assertEqual(Bulletin.objects.filter(round=source).count(),2)

    def test_advance_does_not_publish_the_unpublished_last_athlete(self):
        source,target,edited=self.legacy_correction()
        freeze(edited,self.host,withdrawn=True)
        self.assertEqual(self.advance(source,target).status_code,400)
        edited.refresh_from_db()
        self.assertEqual(edited.status,"已确认")

    def test_failed_advancement_rolls_back_legacy_publication(self):
        source,target,edited=self.legacy_correction()
        Attempt.objects.create(round=target,sequence=1,bib="9",name="手工编排",dd=3,code="A",ramp="1")
        self.assertEqual(self.advance(source,target).status_code,400)
        edited.refresh_from_db()
        self.assertEqual(edited.status,"已确认")
        self.assertEqual(Bulletin.objects.filter(round=source).count(),1)

    def test_overall_keeps_all_scores_with_one_final_rank(self):
        from .report_center import document,render_document
        from pypdf import PdfReader
        from io import BytesIO
        first=self.phase("决赛第1轮",target="决赛第2轮",all_advance=True)
        final=self.phase("决赛第2轮",carry_score=True)
        self.entries(first,2)
        self.publish(first,{1:45,2:25})
        self.assertEqual(self.advance(first,final).status_code,302)
        self.publish(final,{1:26,2:34})
        report=document(final,'overall')
        text=PdfReader(BytesIO(render_document(report))).pages[0].extract_text()
        for value in ('决赛第1轮','决赛第2轮','45.00','26.00','71.00','25.00','34.00','59.00'):
            self.assertIn(value,text)
        self.assertEqual(text.count('选手1'),1)
        self.assertNotIn('J1',text)

    def test_overall_only_uses_placing_stage(self):
        from .report_center import document,render_document
        from pypdf import PdfReader
        from io import BytesIO
        qualifier=self.phase("预赛",1,"决赛",jumps=2,aggregation="best")
        final=self.phase("决赛")
        for bib,points in enumerate(((81,71),(51,61),(55,45)),1):
            for n,score in enumerate(points,1):
                a=Attempt.objects.create(round=qualifier,bib=str(bib),sequence=bib,jump=n,
                    name=f"选手{bib}",code=f"A{bib}{n}",dd=3,ramp="1",
                    status="已公布",outcome="已确认",score=score)
        freeze(a,self.host)
        self.assertEqual(self.advance(qualifier,final).status_code,302)
        Attempt.objects.filter(round=final).update(code="FINAL")
        self.publish(final,{1:73})
        report=document(final,"overall")
        self.assertEqual([[j["code"] for j in entry["jumps"]] for group in report["groups"]
                          for entry in group["entries"]],[["FINAL"],["A22"],["A31"]])
        text=PdfReader(BytesIO(render_document(report))).pages[0].extract_text()
        for value in ("73.00","61.00","55.00"):
            self.assertIn(value,text)
        for value in ("81.00","71.00","51.00","45.00","本轮成绩"):
            self.assertNotIn(value,text)
