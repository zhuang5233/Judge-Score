from io import BytesIO
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from pypdf import PdfReader

import team_settings
from .certificate_layout import default_layout
from .models import Attempt, Device, Event, Meeting, Registration, ReportBook, Round, Scorecard
from .reports import freeze
from .terminal_keys import code_for


class PrintStationTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("printing-owner")
        self.client.force_login(self.admin)
        meeting = Meeting.objects.create(title="打印联调")
        self.event = Event.objects.create(title="本届个人", meeting=meeting, date="2026-12-13", venue="雪场")
        other = Event.objects.create(title="同届双人", meeting=meeting, date=self.event.date, venue="雪场")
        outside = Event.objects.create(title="其他赛事", date=self.event.date, venue="另一场地")
        self.r, self.sibling, self.outside = [
            Round.objects.create(event=e, discipline="AE", group="男子成年组", name="决赛",
                                 basis="测试", quota=0, phase="完赛") for e in (self.event, other, outside)
        ]
        person = Registration.objects.create(event=self.event, discipline="AE", group=self.r.group,
                                             code="entry-1", name="打印选手", unit="甲队", bib="1")
        self.attempt = Attempt.objects.create(round=self.r, registration=person, bib="1", unit=person.unit,
                                             name=person.name, sequence=1, code="bFF", dd=3, ramp="1",
                                             status="已公布", outcome="已确认", score=63)
        for seat in range(1, 6):
            Scorecard.objects.create(attempt=self.attempt, seat=seat, values=["1", "4", "2"], operator=self.admin)
        freeze(self.attempt, self.admin)
        self.issue = f"/event/{self.event.pk}/issue/"
        self.assertEqual(self.client.post(self.issue, {"position":"竞赛秘书","name":"秘书甲"}).status_code,302)
        self.device = Device.objects.get(event=self.event, position="竞赛秘书")
        self.prefix = f"/terminal/{self.device.pk}"
        self.port = Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1")
        self.field = override_settings(ROOT_URLCONF="team_urls", MIDDLEWARE=team_settings.MIDDLEWARE,
                                       SESSION_COOKIE_NAME=team_settings.SESSION_COOKIE_NAME,
                                       CSRF_COOKIE_NAME=team_settings.CSRF_COOKIE_NAME)

    def enter(self):
        pin = code_for(self.device.entry_seed)
        pair = self.port.get(f"/{pin}", follow=True)
        self.assertContains(pair,"秘书甲")
        response = self.port.post(pair.wsgi_request.path, {"csrfmiddlewaretoken":str(pair.context["csrf_token"])}, follow=True)
        self.assertContains(response,"报表目录")
        return response

    def test_secretary_prints_reports_and_certificates_with_scoped_session(self):
        with TemporaryDirectory() as folder, self.field:
            home = self.enter()
            self.assertContains(home,"同届双人")
            self.assertNotContains(home,"其他赛事")
            self.assertNotContains(home,"排名晋级")
            self.assertNotContains(home,'name="directory"')
            url = f"{self.prefix}/event/{self.event.pk}/reports/"
            for kind in ("results","overall","start","confirm","bib"):
                response = self.port.get(url, {"doc":f"{kind}:{self.r.pk}"})
                self.assertEqual(response.status_code,200)
                self.assertIn("打印选手",PdfReader(BytesIO(response.content)).pages[0].extract_text())
            csrf = str(home.context["csrf_token"])
            response = self.port.post(url, {"doc":f"results:{self.r.pk}","op":"publish","directory":folder,
                                             "csrfmiddlewaretoken":csrf}, follow=True)
            self.assertEqual(response["Content-Type"],"application/pdf")
            self.assertFalse(list(Path(folder).iterdir()))
            book = ReportBook.objects.get(issuer=self.device.account)
            self.assertContains(self.port.get(f"{self.prefix}/?page=print-books"),str(book.pk))
            merged = self.port.get(f"{self.prefix}/meet/{self.event.meeting_id}/book/", {"edition":book.pk})
            self.assertEqual(merged["Content-Type"],"application/pdf")
            self.assertTrue(b"".join(merged.streaming_content).startswith(b"%PDF"))
            page = self.port.get(f"{self.prefix}/?page=certificates")
            self.assertContains(page,'id="certificateWorkbench"')
            for path in set(re.findall(r'(?:src|href)="(/static/competition/[^"]+)"',page.content.decode())):
                response = self.port.get(path)
                self.assertEqual(response.status_code,200,path)
                self.assertTrue(b"".join(response.streaming_content))
            cert_url = f"{self.prefix}/round/{self.r.pk}/certificates/"
            info = self.port.get(cert_url+"data/").json()
            data = dict(source=info["source"],scope="round",mode="person",date_text="2026年12月13日",
                        layout=json.dumps(default_layout()),keys=json.dumps([info["variants"]["round"]["person"][0]["key"]]))
            pdf = self.port.post(cert_url+"print/", data, HTTP_X_CSRFTOKEN=str(page.context["csrf_token"]))
            self.assertEqual(pdf.status_code,200)
            self.assertEqual(pdf["Content-Type"],"application/pdf")
            templates=f"{self.prefix}/event/{self.event.pk}/certificate-templates/"
            saved=self.port.post(templates, {"name":"套打模板","layout":data["layout"]},HTTP_X_CSRFTOKEN=csrf)
            self.assertEqual(saved.status_code,200)

    def test_print_binding_excludes_other_events_and_competition_operations(self):
        with self.field:
            home = self.enter()
            csrf = str(home.context["csrf_token"])
            for path in (f"/?round={self.outside.pk}", f"/event/{self.outside.event_id}/reports/?doc=start:{self.outside.pk}",
                         f"/round/{self.outside.pk}/certificates/data/", "/?page=rank", "/library/export/"):
                self.assertEqual(self.port.get(self.prefix+path).status_code,404,path)
            self.assertEqual(self.port.get(f"{self.prefix}/?round={self.sibling.pk}").status_code,200)
            self.assertEqual(self.port.post(f"{self.prefix}/attempt/{self.attempt.pk}/",{"op":"card","csrfmiddlewaretoken":csrf}).status_code,403)
            self.assertEqual(self.port.get(f"{self.prefix}/round/{self.r.pk}/viewer/").status_code,403)
        self.client.post(self.issue, {"position":"竞赛秘书","op":"revoke"})
        with self.field:
            self.assertNotEqual(self.port.get(self.prefix+"/").status_code,200)
