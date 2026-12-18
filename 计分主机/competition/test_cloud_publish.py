import json
from unittest.mock import patch
from django.contrib.auth.models import User,Group
from django.db import connection,transaction
from django.test import TestCase,TransactionTestCase
from django.utils import timezone
from .models import Event,Meeting,Round,Attempt,Scorecard,CloudConnection,PublicFeed,HostNetwork
from .public_snapshot import snapshot
from .cloud_publish import sync_once,endpoint
from .team_network import lan_address
from public_results.protocol import validate


class CloudPublishingTests(TestCase):
    def setUp(self):
        self.admin=User.objects.create_superuser('cloud-admin')
        self.client.force_login(self.admin)
        self.meeting=Meeting.objects.create(title='云端测试')
        self.event=Event.objects.create(meeting=self.meeting,title='个人',date='2026-12-12',venue='雪场')
        self.round=Round.objects.create(event=self.event,name='预赛',group='男子',discipline='AE',quota=1,basis='本场',phase='开始')
        self.a=Attempt.objects.create(round=self.round,sequence=1,bib='01',name='当前选手',unit='甲队',code='bFF',dd=3,ramp='2',status='收分中')
        self.b=Attempt.objects.create(round=self.round,sequence=2,bib='02',name='下一选手',unit='乙队',code='bFF',dd=3,ramp='2')
        self.meeting.live_round=self.round.pk;self.meeting.save()
        self.config=CloudConnection.objects.create(pk=1,endpoint='https://scores.example.com',token='test-token-for-public-1234567890123456')
        self.feed=PublicFeed.objects.create(meeting=self.meeting,enabled=True)

    def score(self):
        for seat in range(1,6):Scorecard.objects.create(attempt=self.a,seat=seat,values=['1.5','4.0','2.5'],operator=self.admin)

    def test_unpublished_scores_and_cards_never_enter_public_payload(self):
        self.score()
        value=snapshot(self.feed)
        self.assertEqual(value['rounds'][0]['rows'],[])
        self.assertEqual(value['rounds'][0]['standings'],[])
        self.assertEqual(value['rounds'][0]['current']['name'],'当前选手')
        self.assertNotIn('cards',json.dumps(value))
        self.assertNotIn('values',json.dumps(value))
        self.a.override_score='999.99';self.a.save()
        self.assertNotIn('999.99',json.dumps(snapshot(self.feed)))

    def test_switch_and_correction_publish_only_frozen_versions(self):
        for n in range(1,6):
            self.client.post(f'/attempt/{self.a.pk}/',dict(op='card',seat=n,part=['1.5','4.0','2.5']))
        self.assertEqual(snapshot(self.feed)['rounds'][0]['rows'],[])
        self.assertEqual(self.client.post(f'/attempt/{self.b.pk}/',dict(op='activate')).status_code,302)
        value=snapshot(self.feed)['rounds'][0]
        self.assertEqual(value['rows'][0]['score'],'72.00')
        self.assertEqual(value['current']['name'],'下一选手')
        self.assertEqual(value['standings'][0]['unit'],'甲队')
        card=Scorecard.objects.get(attempt=self.a,seat=1)
        self.client.post(f'/attempt/{self.a.pk}/',dict(op='correct',seat=1,before=str(card.values),part=['1.7','4.5','2.8']))
        new=snapshot(self.feed)['rounds'][0]
        self.assertGreater(new['version'],value['version'])
        self.assertNotIn('cards',json.dumps(new))

    def test_overall_results_preserve_event_metadata(self):
        from .models import Bulletin
        rank=dict(bib=self.a.bib,name=self.a.name,score="72.00",rank=1)
        row=dict(id=self.a.pk,sequence=1,bib=self.a.bib,name=self.a.name,unit=self.a.unit,
                 team="",member=None,code=self.a.code,dd="3",ramp="2",jump=1,outcome="已确认",score="72.00")
        Bulletin.objects.create(round=self.round,version=1,issuer=self.admin,
            content=dict(rows=[row],standings=[rank],overall=[dict(rank,phase=self.round.name)],published_id=self.a.pk))
        data=snapshot(self.feed,True)
        self.assertEqual(data["venue"],self.event.venue)
        self.assertEqual(data["rounds"][0]["overall"],[dict(rank,unit=self.a.unit)])

    def test_broken_snapshot_does_not_block_other_feeds(self):
        second=PublicFeed.objects.create(event=self.event,enabled=True)
        def fail_if_first(pk,config):
            if pk==self.feed.pk:
                raise AttributeError("venue")
        with patch("competition.cloud_publish.sync_feed",side_effect=fail_if_first) as send:
            with self.assertLogs("competition.cloud_publish",level="ERROR"):
                sync_once()
        self.assertEqual(send.call_count,2)
        self.assertIn(second.pk,[call.args[0] for call in send.call_args_list])
        self.feed.refresh_from_db()
        self.assertTrue(self.feed.error)
        self.assertEqual(self.feed.acknowledged,0)

    def test_graphics_start_order_excludes_private_data(self):
        self.score()
        value=snapshot(self.feed,True)
        stage=value["rounds"][0]
        self.assertEqual([r["id"] for r in stage["starts"]],[self.a.pk,self.b.pk])
        self.assertEqual(stage["overall"],[])
        self.assertEqual(stage["qualified"],[])
        self.assertNotIn("cards",json.dumps(value))
        stage["starts"][0]["score"]=123
        with self.assertRaises(ValueError):validate(value)

    def test_payload_rejects_added_or_nested_private_fields(self):
        value=snapshot(self.feed);value['rounds'][0]['cards']=[1]
        with self.assertRaises(ValueError):validate(value)
        value=snapshot(self.feed);value['rounds'][0]['current']['name']={'cards':[1]}
        with self.assertRaises(ValueError):validate(value)

    def test_offline_retry_is_durable_and_same_version_is_reused(self):
        with patch('competition.cloud_publish.call',side_effect=ValueError('断网')):sync_once()
        self.feed.refresh_from_db();revision=self.feed.revision
        self.assertGreater(revision,0);self.assertEqual(self.feed.acknowledged,0);self.assertEqual(self.feed.error,'断网')
        with patch('competition.cloud_publish.call',return_value={'revision':revision}) as send:sync_once()
        self.feed.refresh_from_db();self.assertEqual(self.feed.acknowledged,revision);self.assertEqual(self.feed.error,'')
        self.assertEqual(send.call_args.args[2]['revision'],revision)
        with patch('competition.cloud_publish.call') as send:sync_once()
        send.assert_not_called()

    def test_revision_ack_does_not_clear_newer_pending_update(self):
        def upload(config,path,body):
            PublicFeed.objects.filter(pk=self.feed.pk).update(revision=body['revision']+1)
            return {'revision':body['revision']}
        with patch('competition.cloud_publish.call',side_effect=upload):sync_once()
        self.feed.refresh_from_db();self.assertLess(self.feed.acknowledged,self.feed.revision)

    def test_stop_keeps_last_public_data_and_sends_pause_once(self):
        value=snapshot(self.feed);self.feed.payload=value;self.feed.revision=1;self.feed.acknowledged=1;self.feed.save()
        response=self.client.post(f'/event/{self.event.pk}/public-feed/',{'op':'stop','round':self.round.pk})
        self.assertEqual(response.status_code,302);self.feed.refresh_from_db()
        self.assertFalse(self.feed.payload['publishing']);self.assertFalse(self.feed.enabled)
        with patch('competition.cloud_publish.call',return_value={'revision':2}):sync_once()
        with patch('competition.cloud_publish.call') as send:sync_once()
        send.assert_not_called()

    def test_meeting_scope_is_shared_across_independent_events(self):
        other=Event.objects.create(meeting=self.meeting,title='双人',kind='AES',date='2026-12-12',venue='雪场')
        pair=Round.objects.create(event=other,name='决赛',group='双人',discipline='AES',quota=0,basis='本场',precision='full')
        value=snapshot(self.feed);self.assertEqual(len(value['rounds']),2)
        self.client.post(f'/event/{other.pk}/public-feed/',{'op':'start','round':pair.pk})
        self.assertEqual(PublicFeed.objects.count(),1)

    def test_only_admin_can_change_connection_network_and_feed(self):
        judge=User.objects.create_user('cloud-j1',is_staff=True);judge.groups.add(Group.objects.get(name='J1'));self.client.force_login(judge)
        for path in ('/cloud/configure/','/cloud/check/','/network/',f'/event/{self.event.pk}/public-feed/'):
            self.assertEqual(self.client.post(path,{}).status_code,403)
        self.assertEqual(self.client.get(f'/event/{self.event.pk}/public-feed/status/').status_code,403)

    def test_configuration_keeps_saved_secret_and_never_renders_it(self):
        self.assertEqual(self.client.post('/cloud/configure/',dict(endpoint='https://other.example.com/live',round=self.round.pk,token='')).status_code,302)
        self.config.refresh_from_db();self.assertEqual(self.config.endpoint,'https://other.example.com');self.assertTrue(self.config.token)
        response=self.client.get(f'/?page=network&round={self.round.pk}')
        self.assertNotContains(response,self.config.token);self.assertContains(response,'外网成绩');self.assertContains(response,'场内网卡')
        for value in ('http://example.com','https://user:pass@example.com','https://example.com/path'):
            with self.assertRaises(ValueError):endpoint(value)

    def test_selected_lan_address_does_not_follow_internet_route(self):
        HostNetwork.objects.create(pk=1,address='192.168.1.20')
        with patch.dict('os.environ',{},clear=True),patch('socket.socket') as socket:
            self.assertEqual(lan_address(),'192.168.1.20');socket.assert_not_called()
        with patch('competition.network_settings.interfaces',return_value=[{'name':'en7','address':'192.168.1.20'}]):
            response=self.client.post('/network/',{'address':'192.168.1.20','round':self.round.pk});self.assertEqual(response.status_code,302)
            self.assertEqual(self.client.post('/network/',{'address':'192.168.2.99','round':self.round.pk}).status_code,400)

    def test_check_requires_server_identity_and_receipt(self):
        with patch('competition.cloud_publish.call',return_value={'ok':True}):
            self.assertEqual(self.client.post('/cloud/check/').status_code,200)
        self.config.refresh_from_db();self.assertIsNotNone(self.config.checked_at)
        with patch('competition.cloud_publish.call',side_effect=ValueError('密钥错误')):
            self.assertEqual(self.client.post('/cloud/check/').status_code,502)
        self.config.refresh_from_db();self.assertIsNone(self.config.checked_at)

    def test_device_links_and_network_are_separate_menu_pages(self):
        devices=self.client.get(f'/?page=devices&round={self.round.pk}')
        network=self.client.get(f'/?page=network&round={self.round.pk}')
        self.assertContains(devices,'设备链接');self.assertContains(devices,'网络部署')
        self.assertContains(devices,'岗位与执裁人员');self.assertNotContains(devices,'id="cloudConfig"')
        self.assertContains(network,'id="cloudConfig"');self.assertNotContains(network,'岗位与执裁人员')
        self.assertNotContains(network,'只同步已公布成绩，不上传裁判小分。')
        self.assertNotContains(network,'停止发布后，外网保留最后同步成绩并标记停止更新。')

    def test_audience_entry_appears_only_after_successful_sync(self):
        path=f'/?page=network&round={self.round.pk}'
        self.config.checked_at=timezone.now();self.config.save()
        self.feed.revision=1;self.feed.save()
        self.assertNotContains(self.client.get(path),'id="publicAddress"')
        state=self.client.get(f'/event/{self.event.pk}/public-feed/status/').json()
        self.assertEqual(state['public_url'],'');self.assertEqual(state['entry_html'].strip(),'')
        self.feed.acknowledged=1;self.feed.synced_at=timezone.now();self.feed.save()
        self.assertContains(self.client.get(path),'id="publicAddress"');self.assertContains(self.client.get(path),'id="publicQr"')
        state=self.client.get(f'/event/{self.event.pk}/public-feed/status/').json()
        self.assertIn(self.feed.code,state['public_url']);self.assertIn('id="publicAddress"',state['entry_html'])
        self.feed.enabled=False;self.feed.save()
        self.assertContains(self.client.get(path),'id="publicAddress"')

    def test_changing_connection_waits_for_a_new_server_ack(self):
        self.feed.revision=1;self.feed.acknowledged=1;self.feed.synced_at=timezone.now();self.feed.save()
        response=self.client.post('/cloud/configure/',dict(endpoint='https://new.example.com',token='',round=self.round.pk))
        self.assertRedirects(response,f'/?page=network&round={self.round.pk}')
        self.assertNotContains(self.client.get(response.url),'id="publicAddress"')
        self.feed.refresh_from_db();self.assertEqual(self.feed.acknowledged,0);self.assertIsNone(self.feed.synced_at)

    def test_old_server_reply_cannot_reveal_new_server_entry(self):
        def upload(config,path,body):
            self.client.post('/cloud/configure/',dict(endpoint='https://new.example.com',token='',round=self.round.pk))
            return {'revision':body['revision']}
        with patch('competition.cloud_publish.call',side_effect=upload):sync_once()
        self.feed.refresh_from_db();self.assertEqual(self.feed.acknowledged,0);self.assertIsNone(self.feed.synced_at)


class PublicPublicationNotificationTests(TransactionTestCase):
    def test_only_committed_publications_notify_the_sender(self):
        from .reports import freeze
        user=User.objects.create_superuser('public-publisher-admin')
        event=Event.objects.create(title='发布测试',date='2026-12-16',venue='雪场')
        round_obj=Round.objects.create(event=event,name='决赛',group='男子',discipline='AE',quota=0,basis='本场')
        attempt=Attempt.objects.create(round=round_obj,sequence=1,bib='01',name='测试选手',unit='甲队',
                                       code='bFF',dd=3,ramp='2',status='已公布',score='72.00',outcome='已确认')
        with connection.Database.connect(**connection.get_connection_params(),autocommit=True) as listener:
            listener.execute('LISTEN yiwei_public_update')
            with transaction.atomic():
                freeze(attempt,user)
                transaction.set_rollback(True)
            self.assertEqual(list(listener.notifies(timeout=.05,stop_after=1)),[])
            with transaction.atomic():
                freeze(attempt,user)
                self.assertEqual(list(listener.notifies(timeout=.05,stop_after=1)),[])
            signals=list(listener.notifies(timeout=1,stop_after=1))
            self.assertEqual([signal.channel for signal in signals],['yiwei_public_update'])
