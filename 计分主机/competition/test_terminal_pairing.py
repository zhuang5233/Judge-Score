from urllib.parse import urlsplit
import re
from unittest.mock import patch
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from .models import Event,Official,Round,Attempt,Device,Scorecard


class TerminalPairingTests(TestCase):
    def test_field_listener_serves_every_asset_referenced_by_the_scoring_page(self):
        pin=self.code("J4",official="",name="裁判4")
        browser=self.paired_browser(pin)
        html=browser.get("/").content.decode()
        paths=set(re.findall(r'(?:src|href)="(/static/competition/[^\"]+)"',html))
        self.assertTrue(paths)
        with override_settings(ROOT_URLCONF="team_urls"):
            for path in paths:
                with self.subTest(path=path):
                    response=browser.get(path)
                    self.assertEqual(response.status_code,200)
                    self.assertNotIn("text/html",response["Content-Type"])
                    self.assertTrue(b"".join(response.streaming_content))
            self.assertEqual(browser.get("/static/competition/certificates.js").status_code,404)

    def test_separate_seats_in_one_browser_keep_their_sessions_and_csrf(self):
        shared=Client(enforce_csrf_checks=True)
        paths={}
        for pos in ("J1","J4","J5","裁判长","播报员"):
            pin=self.code(pos,official="",name=pos)
            page=shared.get("/"+pin,follow=True)
            self.assertEqual(page.status_code,200)
            self.assertEqual(shared.post(page.wsgi_request.path,{"csrfmiddlewaretoken":str(page.context["csrf_token"])}).status_code,302)
            paths[pos]=f"/terminal/{Device.objects.get(event=self.event,position=pos).pk}"
        attempt=Attempt.objects.create(round=self.r,status="收分中",sequence=1,bib="1",name="选手",code="bFF",ramp="1",dd=3)
        for pos,prefix in paths.items():
            page=shared.get(prefix+"/")
            self.assertEqual(page.context["job"],pos)
            state=shared.get(prefix+"/terminal-session/").json()
            self.assertEqual(state["operator"],Device.objects.get(event=self.event,position=pos).account_id)
            live=shared.get(prefix+f"/live/{self.r.pk}/?once=1&terminal=1").json()
            self.assertEqual(live["operator"],state["operator"])
        prefix=paths["J4"]
        state=shared.get(prefix+"/terminal-session/").json()
        data=dict(op="card",seat=4,operator=state["operator"],values="1 4 2",reason="本席提交",csrfmiddlewaretoken=state["csrf"])
        self.assertEqual(shared.post(prefix+f"/attempt/{attempt.pk}/",data).status_code,302)
        self.assertEqual(Scorecard.objects.get(attempt=attempt).seat,4)
        self.assertEqual(shared.post(prefix+f"/attempt/{attempt.pk}/",{**data,"seat":5}).status_code,403)

    def paired_browser(self, pin, browser=None):
        browser=browser or Client(enforce_csrf_checks=True)
        page=browser.get("/join/")
        response=browser.post("/join/",{"code":pin,"csrfmiddlewaretoken":str(page.context["csrf_token"])})
        self.assertEqual(response.status_code,302)
        return browser

    def test_j4_corrects_after_five_cards_and_token_rotation(self):
        attempt=Attempt.objects.create(round=self.r,status="收分中",sequence=1,bib="1",name="选手",code="bFF",ramp="1",dd=3)
        action=f"/attempt/{attempt.pk}/"
        browsers={}
        pins={}
        for seat in range(1,6):
            pins[seat]=self.code(f"J{seat}",official="",name=f"裁判{seat}")
            browser=self.paired_browser(pins[seat])
            browsers[seat]=browser
            page=browser.get("/")
            self.assertEqual(browser.post(action,dict(op="card",seat=seat,reason="本席提交",part=["1","4","2"],
                operator=page.context["request"].user.pk,csrfmiddlewaretoken=str(page.context["csrf_token"]))).status_code,302)
        self.assertEqual(Scorecard.objects.filter(attempt=attempt).count(),5)
        j4=browsers[4]
        old=j4.get("/")
        data=dict(op="card",seat=4,reason="本席提交",part=["1.5","4","2"],card_before='["1", "4", "2"]',
            operator=old.context["request"].user.pk,csrfmiddlewaretoken=str(old.context["csrf_token"]))
        self.paired_browser(pins[4],j4)
        self.assertEqual(j4.post(action,data).status_code,403)
        state=j4.get("/terminal-session/")
        self.assertEqual(state.json()["operator"],int(data["operator"]))
        self.assertIn("no-store",state["Cache-Control"])
        data["csrfmiddlewaretoken"]=state.json()["csrf"]
        self.assertEqual(j4.post(action,data).status_code,302)
        self.assertEqual(Scorecard.objects.get(attempt=attempt,seat=4).values,["1.5","4","2"])
        self.assertEqual(Scorecard.objects.filter(attempt=attempt,values=["1","4","2"]).count(),4)

    def test_shared_browser_reports_seat_switch_and_rejects_old_signer(self):
        attempt=Attempt.objects.create(round=self.r,status="收分中",sequence=1,bib="1",name="选手",code="bFF",ramp="1",dd=3)
        pin4=self.code("J4",official="",name="裁判4")
        pin5=self.code("J5",official="",name="裁判5")
        shared=self.paired_browser(pin4)
        j4=shared.get("/terminal-session/").json()["operator"]
        self.paired_browser(pin5,shared)
        state=shared.get("/terminal-session/").json()
        self.assertNotEqual(state["operator"],j4)
        self.assertEqual(shared.post(f"/attempt/{attempt.pk}/",dict(op="card",seat=4,operator=j4,
            part=["1","4","2"],csrfmiddlewaretoken=state["csrf"])).status_code,409)
        self.assertFalse(Scorecard.objects.filter(attempt=attempt).exists())
        self.assertEqual(Client().get("/terminal-session/").status_code,401)

    def setUp(self):
        cache.clear()
        self.admin=User.objects.create_superuser("终端管理员")
        self.client.force_login(self.admin)
        self.event=Event.objects.create(title="场内联调",date="2026-12-05")
        self.r=Round.objects.create(phase="开始",event=self.event,name="预赛",discipline="AE",quota=0,basis="测试",group="男子")
        self.official=Official.objects.create(event=self.event,position="J1",category="评分裁判",name="周裁判",unit="吉林")
        self.issue=f"/event/{self.event.pk}/issue/"

    def code(self,pos="J1",**extra):
        data=dict(position=pos,association=1,round=self.r.pk,official=self.official.pk)
        response=self.client.post(self.issue,{**data,**extra})
        self.assertRedirects(response,f"/?page=devices&round={self.r.pk}#terminal-{Device.objects.get(position=pos,event=self.event).pk}",fetch_redirect_response=False)
        return self.row(pos).entry_code

    def row(self,pos):
        response=self.client.get(f"/?page=devices&round={self.r.pk}")
        self.assertIn("no-store",response["Cache-Control"])
        return next(d for d in response.context["devices"] if d.position==pos)

    def test_name_scope_history_and_return(self):
        other=Event.objects.create(title="其他比赛",date="2026-12-05")
        wrong=Official.objects.create(event=other,position="J1",category="评分裁判",name="其他",unit="其他")
        self.assertEqual(self.client.post(self.issue,dict(position="J1",official=wrong.pk)).status_code,404)
        self.assertEqual(self.client.post(self.issue,dict(position="J6")).status_code,400)
        pin=self.code()
        judge=Client()
        self.assertEqual(judge.post("/join/",{"code":pin[:4]+" "+pin[4:]}).status_code,302)
        self.assertContains(judge.get("/"),"J1 · 周裁判")
        self.assertEqual(Client().post("/join/",{"code":pin}).status_code,302)
        attempt=Attempt.objects.create(round=self.r,status="收分中",sequence=1,bib="1",name="队员",code="bFF",ramp="1",dd=3)
        self.assertEqual(judge.post(f"/attempt/{attempt.pk}/",dict(op="card",seat=1,values="1 4 2",reason="本席逐项提交")).status_code,302)
        new=self.code(official="",name="王裁判")
        self.assertEqual(judge.get("/").status_code,302)
        self.assertEqual(Scorecard.objects.get().operator.first_name,"周裁判")
        self.assertEqual(Client().post("/join/",{"code":new}).status_code,302)

    @patch("competition.pairing.portal_origin",return_value="http://venue.test:8476")
    @patch("competition.team_declarations.portal_origin",return_value="http://venue.test:8476")
    def test_persistent_links_and_codes(self, page_origin, origin):
        for pos in ("J1","裁判长","播报员"):
            pin=self.code(pos)
            with patch("competition.team_declarations.portal_origin",return_value=""):
                row=self.row(pos)
                path=urlsplit(row.entry_url).path
                self.assertEqual(row.entry_url,"http://venue.test:8476/"+pin)
                self.assertContains(Client().get(path+"/",follow=True),self.official.name)
                response=self.client.get(f"/?page=devices&round={self.r.pk}")
                self.assertContains(response,row.entry_url)
                self.assertContains(response,f"{pin[:4]} {pin[4:]}")
            for _ in range(2):
                terminal=Client()
                self.assertContains(terminal.get(path,follow=True),self.official.name)
                self.assertEqual(terminal.post(path).status_code,302)
            self.assertEqual(self.code(pos),pin)
            self.assertEqual(urlsplit(self.row(pos).entry_url).path,path)
            self.assertEqual(Client().post("/join/",{"code":pin}).status_code,302)
            self.assertTrue(self.row(pos).paired)
            self.assertEqual(self.client.post(self.issue,dict(position=pos,op="revoke")).status_code,302)
            self.assertEqual(terminal.get("/").status_code,302)
            self.assertEqual(Client().post(path).status_code,400)
            self.assertEqual(Client().post("/join/",{"code":pin}).status_code,400)
            after=self.code(pos)
            self.assertNotEqual(after,pin)
            self.assertEqual(Client().post(path).status_code,400)

    def test_throttle(self):
        for _ in range(12): self.assertEqual(Client().post("/join/",{"code":"bad"}).status_code,400)
        self.assertEqual(Client().post("/join/",{"code":"bad"}).status_code,429)
        self.assertEqual(Client().get("/00000000").status_code,429)
        cache.clear()
