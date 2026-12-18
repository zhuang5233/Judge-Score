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

@override_settings(INGEST_TOKEN=TOKEN, ALLOWED_HOSTS=['testserver'])
class GraphicsTests(TestCase):
    def test_graphics_overall_matches_eliminated_entrant_not_bib_alone(self):
        from .graphics import link
        payload=copy.deepcopy(PAYLOAD)
        first=payload['rounds'][0]
        row=dict(bib='3',name='甲',unit='甲队',score='',rank=None)
        first.update(rows=[dict(bib='3',outcome='DNS',score='')],standings=[row])
        final=dict(first,id='2',name='决赛',rows=[],standings=[],overall=[row])
        payload['rounds'].append(final)
        feed=Feed.objects.create(code='aabbccddeeff',revision=1,payload=payload,graphics_key='demo',
                                 cue=dict(t=8,stage='2',auto=False))
        url=link(feed,'output')+'state/'
        self.assertEqual(self.client.get(url).json()['payload']['rounds'][0]['overall'][0]['outcome'],'DNS')
        final['overall']=[dict(row,name='乙',unit='乙队')]
        feed.save(update_fields=['payload'])
        self.assertNotIn('outcome',self.client.get(url).json()['payload']['rounds'][0]['overall'][0])

    def test_graphics_exception_totals_only_follow_published_rows(self):
        from .graphics import link
        payload=copy.deepcopy(PAYLOAD)
        stage=payload['rounds'][0]
        for i,outcome in enumerate(('DNS','DNF','DSQ','退赛'),1):
            stage['rows'].append(dict(bib=str(i),outcome=outcome,score=''))
            stage['standings'].append(dict(bib=str(i),name=outcome,unit='甲队',rank=None,score=''))
        stage['overall']=copy.deepcopy(stage['standings'])
        feed=Feed.objects.create(code='aabbccddeeff',revision=1,payload=payload,graphics_key='demo',
                                 cue=dict(t=5,stage='1',auto=False))
        for role in ('director','output'):
            published=self.client.get(link(feed,role)+'state/').json()['payload']['rounds'][0]
            for table in ('standings','overall'):
                self.assertEqual([row.get('outcome') for row in published[table]],['DNS','DNF','DSQ','退赛'])
        feed.refresh_from_db()
        self.assertEqual(feed.payload,payload)

    def test_graphics_team_and_pair_keep_valid_scores(self):
        from .graphics import link
        for discipline in ('AET','AES'):
            with self.subTest(discipline=discipline):
                payload=copy.deepcopy(PAYLOAD)
                stage=payload['rounds'][0]
                stage['discipline']=discipline
                for bib,score in [('1',''),('2','75.50'),('3',0)]:
                    stage['rows'].append(dict(team=bib,bib=bib+'-1' if discipline=='AET' else bib,outcome='DNF',score=''))
                    stage['standings'].append(dict(bib=bib,name='队员',unit='甲队',score=score))
                feed=Feed.objects.create(code='aabbccddeef1' if discipline=='AET' else 'aabbccddeef2',revision=1,payload=payload,graphics_key='demo')
                rows=self.client.get(link(feed,'director')+'state/').json()['payload']['rounds'][0]['standings']
                self.assertEqual([(row['score'],row.get('outcome')) for row in rows],[('', 'DNF'),('75.50',None),(0,None)])

    def test_graphics_fonts_and_no_jump_numbers(self):
        from .graphics import link
        import re
        feed=Feed.objects.create(code='aabbccddeeff',revision=1,payload=PAYLOAD,graphics_key='demo')
        for role in ('director','output'):
            html=self.client.get(link(feed,role)).content.decode()
            self.assertNotRegex(html,r"跳次|safe\(x.jump\)|r.jump\?|Arial|PingFang|Microsoft YaHei")
            urls=set(re.findall(r"url\('(/live/static/competition/graphics-fonts/[^']+)'\)",html))
            self.assertTrue(urls)
            for url in urls:
                response=self.client.get(url)
                self.assertEqual(response.status_code,200)
                self.assertEqual(response['Content-Type'],'font/woff2')
                self.assertEqual(next(iter(response.streaming_content))[:4],b'wOF2')
                response.close()
        self.assertEqual(self.client.get('/live/static/competition/graphics-fonts/other.woff2').status_code,404)

    def test_access_rotation_and_clear(self):
        code='aabbccddeeff'
        Feed.objects.create(code=code,revision=1,payload=PAYLOAD)
        path=f'/live/api/graphics/{code}/'
        def manage(op):
            return self.client.post(path,{'op':op},content_type='application/json',HTTP_AUTHORIZATION='Bearer '+TOKEN)
        self.assertEqual(self.client.post(path).status_code,401)
        links=manage('start').json()
        d,g=links['director'],links['output']
        self.assertNotContains(self.client.get(g),d)
        self.assertEqual(self.client.post(g+'take/').status_code,403)
        def take(value):
            return self.client.post(d+'take/',{'cue':value},content_type='application/json')
        self.assertEqual(take({'html':'<script>'}).status_code,400)
        cue=dict(t=2,stage='1',row='',page=0,msg='',title='',auto=True)
        self.assertEqual(take(cue).status_code,200)
        self.assertEqual(self.client.get(g+'state/').json()['cue'],cue)
        self.assertNotIn(d,self.client.get('/live/'+code+'/data/').content.decode())
        self.assertEqual(take(None).status_code,200)
        self.assertIsNone(self.client.get(g+'state/').json()['cue'])
        self.assertNotEqual(manage('rotate').json()['director'],d)
        self.assertEqual(self.client.get(d).status_code,404)
        self.assertEqual(self.client.get(g+'state/').status_code,404)
        self.assertFalse(manage('stop').json()['enabled'])

    def test_extended_fields_do_not_expand_viewer_api(self):
        payload=copy.deepcopy(PAYLOAD)
        payload["rounds"][0].update(starts=[],qualified=[],overall=[])
        feed=Feed.objects.create(code='aabbccddeeff',revision=1,payload=payload)
        self.assertEqual(self.client.get(f'/live/{feed.code}/data/').json()['payload'],PAYLOAD)


@override_settings(INGEST_TOKEN=TOKEN,ALLOWED_HOSTS=['testserver'])
class PlayoutStreamTests(TransactionTestCase):
    async def test_connected_output_gets_cue_then_revocation(self):
        client=AsyncClient()
        await Feed.objects.acreate(code='aabbccddeeff',revision=1,payload=PAYLOAD)
        async def manage(op):
            return await client.post('/live/api/graphics/aabbccddeeff/',dict(op=op),
                content_type='application/json',headers={'Authorization':'Bearer '+TOKEN})
        links=(await manage('start')).json()
        response=await client.get(links['output']+'events/')
        stream=aiter(response.streaming_content)
        try:
            self.assertIn(b'retry:',await anext(stream))
            self.assertIsNone(json.loads((await anext(stream))[6:])['cue'])
            cue=dict(t=0,stage='1',row='',page=0,msg='',title='',auto=False)
            pending=asyncio.create_task(anext(stream))
            await asyncio.sleep(0)
            await client.post(links['director']+'take/',dict(cue=cue),content_type='application/json')
            self.assertEqual(json.loads((await asyncio.wait_for(pending,1))[6:])['cue'],cue)
            pending=asyncio.create_task(anext(stream))
            await asyncio.sleep(0)
            await manage('rotate')
            self.assertIn(b'revoked',await asyncio.wait_for(pending,1))
        finally:
            await stream.aclose()


@override_settings(ALLOWED_HOSTS=['testserver'])
class GraphicsUnitTests(TestCase):
    def setUp(self):
        from .graphics import link
        data=copy.deepcopy(PAYLOAD)
        data['rounds'][0]['upcoming']=[dict(id=1,unit='长春队'),dict(id=2,unit='吉林队')]
        self.feed=Feed.objects.create(code='112233445566',revision=3,payload=data,graphics_key='demo')
        self.director=link(self.feed,'director')
        self.output=link(self.feed,'output')

    def save(self,aliases,mode='short',version=0):
        return self.client.post(self.director+'units/',dict(mode=mode,aliases=aliases,version=version),
                                content_type='application/json')

    def test_settings_are_scoped_to_graphics_and_survive_feed_refresh(self):
        from .views import save_feed
        original=self.feed.payload
        self.assertEqual(self.client.post(self.output+'units/').status_code,403)
        result=self.save({'长春队':'长春'})
        self.assertEqual(result.status_code,200)
        self.feed.refresh_from_db()
        self.assertEqual(self.feed.payload,original)
        self.assertEqual(self.feed.revision,3)
        save_feed(self.feed.code,dict(revision=4,payload=original))
        self.assertEqual(self.client.get(self.output+'state/').json()['units']['aliases'],{'长春队':'长春'})
        self.assertEqual(self.client.get('/live/112233445566/data/').json()['payload'],original)
        self.assertEqual(self.save({},'full').status_code,409)
        self.assertEqual(self.save({},'full',1).status_code,200)

    def test_unknown_units_and_invalid_input(self):
        self.assertEqual(self.save({'外场队':'外场'}).status_code,400)
        self.assertEqual(self.save({'吉林队':42}).status_code,400)
        self.assertEqual(self.save({},'invalid').status_code,400)
        self.assertEqual(self.save({'吉林队':'吉林'},'smart').status_code,200)


@override_settings(INGEST_TOKEN=TOKEN,ALLOWED_HOSTS=['testserver'])
class GraphicsUnitStreamTests(TransactionTestCase):
    async def test_unit_only_update_reaches_connected_output(self):
        from .graphics import link
        client=AsyncClient()
        payload=copy.deepcopy(PAYLOAD)
        payload["rounds"][0]["upcoming"]=[{"unit":"甲单位"}]
        feed=await Feed.objects.acreate(code='001122334455',revision=1,payload=payload,graphics_key='test')
        response=await client.get(link(feed,'output')+'events/')
        stream=aiter(response.streaming_content)
        try:
            await anext(stream)
            packet=json.loads((await anext(stream))[6:])
            self.assertEqual(packet['units']['version'],0)
            pending=asyncio.create_task(anext(stream))
            await asyncio.sleep(0)
            result=await client.post(link(feed,'director')+'units/',dict(version=0,mode="short",aliases={"甲单位":"甲"}),
                                     content_type='application/json')
            self.assertEqual(result.status_code,200)
            packet=json.loads((await asyncio.wait_for(pending,1))[6:])
            self.assertEqual(packet['units']['aliases'],{"甲单位":"甲"})
            self.assertEqual(packet['revision'],1)
            self.assertNotIn('payload',packet)
        finally:
            await stream.aclose()
