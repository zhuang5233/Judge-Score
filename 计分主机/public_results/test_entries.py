from datetime import timedelta
from uuid import uuid4

from django.test import Client, TestCase, override_settings
from django.utils import timezone

from .models import EntryCatalog


@override_settings(INGEST_TOKEN="entries-test", ALLOWED_HOSTS=["public.test"])
class PublicEntryTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=True, HTTP_HOST="public.test")
        self.code = uuid4()
        self.token = "a" * 32
        from hashlib import sha256
        self.payload = dict(meeting="赛事", title="个人赛", grants={sha256(self.token.encode()).hexdigest(): "甲队"},
                            rosters={}, proposals={}, dd={"bFF": {"M": "3.150", "F": "3.150"}},
                            stages=[dict(id=1, anchor=1, group="男子", title="第一轮", discipline="AE", jumps=1,
                                         rows=[dict(id=2, jump=1, owner="甲队", unit="甲队", closed=False, bib="7",
                                                    name="选手甲", revision=0, sex="M", code="", dd="", ramp="", right="")])])
        self.portal = f"/live/entry/{self.code}/{self.token}/"
        self.exchange = f"/live/api/entry/{self.code}/exchange/"

    def exchange_message(self, enabled=True, generation=1, receipts=None):
        return self.client.post(self.exchange, dict(generation=generation, enabled=enabled,
                                payload=self.payload, receipts=receipts or {}),
                                content_type="application/json", HTTP_AUTHORIZATION="Bearer entries-test")

    def test_unit_team_selection(self):
        self.payload["stages"][0].update(discipline="AET",rows=[])
        self.payload["rosters"]["1"]=dict(candidates=[dict(id="a",name="张",unit="甲队",gender="女",bib="")],
            members=[],slots=["1","2","3"],locked=False,unit_teams=True)
        self.exchange_message()
        response=self.client.get(self.portal)
        self.assertContains(response,'name="unit_team"')
        data=dict(csrfmiddlewaretoken=response.cookies["csrftoken"].value,op="propose",stage="1",
                  generation="1",operation=str(uuid4()),tab="roster")
        self.assertNotContains(response,'name="team_name"')
        self.payload["rosters"]["1"]["team_names"]=True
        self.exchange_message()
        self.assertContains(self.client.get(self.portal),'name="team_name"')
        for missing in ("","3"):
            self.assertEqual(self.client.post(self.portal,dict(data,unit_team=missing)).status_code,400)
        self.assertEqual(self.client.post(self.portal,dict(data,unit_team="2",team_name="吉林长春联队")).status_code,302)
        self.assertEqual(self.exchange_message().json()["queue"][0]["fields"]["unit_team"],"2")
        self.assertEqual(self.exchange_message().json()["queue"][0]["fields"]["team_name"],"吉林长春联队")
        self.payload["proposals"]["p"]=dict(stage=1,owner="甲队",unit_team="2",team_name="吉林长春联队",members=[],invites={"乙队":"待确认"})
        self.exchange_message()
        response=self.client.get(self.portal)
        self.assertContains(response,"二队")
        self.assertContains(response,"吉林长春联队")
        self.assertNotContains(response,'<option value="2">二队')
        self.assertContains(response,'<option value="1">一队')

    def test_named_teams(self):
        self.payload["stages"][0].update(discipline="AET",rows=[])
        self.payload["rosters"]["1"]=dict(candidates=[dict(id="a",name="张",unit="甲队",gender="女",bib="")],
            members=[],slots=["1","2","3"],locked=False,named_teams=True,team_names=True)
        self.exchange_message()
        response=self.client.get(self.portal)
        self.assertNotContains(response,'name="unit_team"')
        self.assertContains(response,'name="team_name"')
        data=dict(csrfmiddlewaretoken=response.cookies["csrftoken"].value,op="propose",stage="1",
                  generation="1",operation=str(uuid4()),tab="roster")
        for invalid in ("","   ","甲"*101):
            self.assertEqual(self.client.post(self.portal,dict(data,team_name=invalid)).status_code,400)
        self.assertEqual(self.client.post(self.portal,dict(data,team_name="吉林长春联队")).status_code,302)
        fields=self.exchange_message().json()["queue"][0]["fields"]
        self.assertNotIn("unit_team",fields)
        self.assertEqual(fields["team_name"],"吉林长春联队")

    def test_lease_auth_and_close(self):
        self.assertEqual(self.client.post(self.exchange).status_code, 401)
        self.assertEqual(self.exchange_message().status_code, 200)
        self.assertContains(self.client.get(self.portal), "申报开放")
        self.assertEqual(self.client.get(self.portal.replace(self.token, "b" * 32)).status_code, 404)
        EntryCatalog.objects.update(synced_at=timezone.now()-timedelta(seconds=21))
        self.assertContains(self.client.get(self.portal), "现场暂未连接")
        self.assertEqual(self.exchange_message(enabled=False, generation=2).status_code, 200)
        self.assertContains(self.client.get(self.portal), "本场申报已关闭")
        self.assertEqual(self.exchange_message(generation=1).status_code, 409)

    def test_https_csrf_idempotence_and_receipt(self):
        self.exchange_message()
        response = self.client.get(self.portal, HTTP_X_FORWARDED_PROTO="https")
        self.assertEqual(response["Referrer-Policy"], "no-referrer")
        cookie = response.cookies["csrftoken"].value
        operation = str(uuid4())
        data = dict(operation=operation, op="motion", stage="1", generation="1", row="2",
                    revision="0", jump="1", code="bFF", ramp="2")
        secure_headers = dict(HTTP_X_FORWARDED_PROTO="https", HTTP_ORIGIN="https://public.test", HTTP_ACCEPT="application/json")
        self.assertEqual(self.client.post(self.portal, data, **secure_headers).status_code, 403)
        data["csrfmiddlewaretoken"] = cookie
        for _ in range(2):
            self.assertEqual(self.client.post(self.portal, data, **secure_headers).status_code, 202)
        self.assertEqual(len(self.exchange_message().json()["queue"]), 1)
        self.exchange_message(receipts={operation: ""})
        self.assertEqual(self.client.get(self.portal+f"receipt/{operation}/").json()["label"], "现场已接收")

    def test_entry_stream_auth_and_reconnect(self):
        from asgiref.sync import async_to_sync
        from .models import EntrySubmission
        from hashlib import sha256
        import json
        async def first(response):
            try:
                return await anext(aiter(response.streaming_content))
            finally:
                await response._iterator.aclose()
        url = "/live/api/entry/events/"
        self.assertEqual(self.client.get(url).status_code, 401)
        self.exchange_message()
        row = EntrySubmission.objects.create(pk=uuid4(), catalog_id=self.code, generation=1,
            grant=sha256(self.token.encode()).hexdigest(), fields=dict(op="motion", stage="1", row="2", jump="1"))
        response = self.client.get(url, HTTP_AUTHORIZATION="Bearer entries-test")
        self.assertEqual(response["X-Accel-Buffering"], "no")
        self.assertEqual(async_to_sync(first)(response), b"data: pending\n\n")
        link = self.portal+f"receipt/{row.pk}/events/"
        self.assertEqual(self.client.get(link.replace(self.token, "b"*32)).status_code, 404)
        self.payload["stages"][0]["rows"][0].update(code="bFF", dd="3.150", revision=1, ramp="2", right="")
        self.exchange_message(receipts={str(row.pk): ""})
        packet = json.loads(async_to_sync(first)(self.client.get(link))[6:])
        self.assertEqual(packet["state"], "done")
        self.assertEqual(packet["motion"]["revision"], 1)
