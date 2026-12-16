import asyncio
import copy
import json
import unittest
from django.conf import settings
if "public_results" not in settings.INSTALLED_APPS:
    raise unittest.SkipTest("Run public mirror tests with cloud_settings")
from django.test import AsyncClient,TestCase,TransactionTestCase,override_settings
from .models import Feed

PAYLOAD=dict(schema=1,title='公开比赛',venue='雪场',date='2026-12-12',publishing=True,live_round='1',rounds=[dict(id='1',event='个人',group='男子',name='预赛',discipline='AE',phase='开始',paused=False,current=None,upcoming=[],rows=[],standings=[],version=0,published_at=None,published_id=None)])
TOKEN='test-public-token-12345678901234567890'


@override_settings(INGEST_TOKEN=TOKEN,ALLOWED_HOSTS=['testserver'])
class PublicMirrorTests(TestCase):
    code='aabbccddeeff'

    def post(self,revision=1,payload=None,token=TOKEN):
        return self.client.post(f'/live/api/feeds/{self.code}/',json.dumps(dict(revision=revision,payload=PAYLOAD if payload is None else payload)),content_type='application/json',HTTP_AUTHORIZATION='Bearer '+token)

    def test_authorized_check_and_no_admin_or_scoring_routes(self):
        self.assertEqual(self.client.post('/live/api/check/').status_code,401)
        self.assertEqual(self.client.post('/live/api/check/',HTTP_AUTHORIZATION='Bearer '+TOKEN).status_code,200)
        for path in ('/','/admin/','/attempt/1/','/cloud/configure/'):
            self.assertEqual(self.client.get(path).status_code,404)
        self.assertEqual(self.post(token='bad').status_code,401)

    def test_idempotence_stale_rejection_and_same_revision_conflict(self):
        self.assertEqual(self.post(2).status_code,200)
        self.assertEqual(self.post(2).status_code,200)
        self.assertEqual(self.post(1).status_code,409)
        changed=copy.deepcopy(PAYLOAD);changed['title']='更正'
        self.assertEqual(self.post(2,changed).status_code,409)
        self.assertEqual(self.post(3,changed).status_code,200)
        self.assertEqual(Feed.objects.get().payload['title'],'更正')

    def test_private_field_rejected_and_public_output_has_no_key(self):
        bad=copy.deepcopy(PAYLOAD);bad['cards']=[1]
        self.assertEqual(self.post(payload=bad).status_code,400)
        self.post()
        result=self.client.get(f'/live/{self.code}/data/')
        self.assertNotIn(TOKEN,result.content.decode())
        self.assertEqual(result.json()['payload'],PAYLOAD)

    def test_board_uses_announcer_layout_and_public_static_allowlist(self):
        self.post()
        page=self.client.get(f'/live/{self.code}/')
        self.assertContains(page,'class="caster"');self.assertContains(page,'跟随现场');self.assertContains(page,'已公布逐跳成绩')
        self.assertNotContains(page,'查看已公布分卡');self.assertNotContains(page,'/attempt/');self.assertNotContains(page,'/terminal/')
        self.assertEqual(page['Cache-Control'],'no-store')
        self.assertEqual(self.client.get('/live/static/competition/public-board.js').status_code,200)
        self.assertEqual(self.client.get('/live/static/competition/cloud-devices.js').status_code,404)
        self.assertEqual(self.client.get(f'/live/{self.code}/?round=999').status_code,404)

    def test_stopped_and_stale_states_are_visible(self):
        from datetime import timedelta
        from django.utils import timezone
        self.post()
        Feed.objects.update(received_at=timezone.now()-timedelta(seconds=40))
        self.assertContains(self.client.get(f'/live/{self.code}/?fragment=1'),'同步中断')
        stopped=copy.deepcopy(PAYLOAD);stopped['publishing']=False;self.post(2,stopped)
        self.assertContains(self.client.get(f'/live/{self.code}/?fragment=1'),'已停止更新')


@override_settings(INGEST_TOKEN=TOKEN,ALLOWED_HOSTS=['testserver'])
class PublicStreamTests(TransactionTestCase):
    async def test_ingest_wakes_an_already_connected_viewer(self):
        client=AsyncClient()
        headers={'Authorization':'Bearer '+TOKEN}
        path='/live/api/feeds/aabbccddeeff/'
        response=await client.post(path,dict(revision=1,payload=PAYLOAD),content_type='application/json',headers=headers)
        self.assertEqual(response.status_code,200)
        response=await client.get('/live/aabbccddeeff/events/')
        stream=aiter(response.streaming_content)
        try:
            self.assertEqual(json.loads((await anext(stream)).removeprefix(b'data: '))['revision'],1)
            pending=asyncio.create_task(anext(stream))
            await asyncio.sleep(0)
            receipt=await client.post(path,dict(revision=2,payload=PAYLOAD),content_type='application/json',headers=headers)
            self.assertEqual(receipt.status_code,200)
            packet=await asyncio.wait_for(pending,timeout=1)
            self.assertEqual(json.loads(packet.removeprefix(b'data: '))['revision'],2)
        finally:
            await stream.aclose()
