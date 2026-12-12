from django.contrib.auth.models import User,Group
from django.test import Client,TestCase
from .models import Attempt,Device,Event,Meeting,Round


class ReplayNavigationTests(TestCase):
    def setUp(self):
        self.event=Event.objects.create(title='回放导航测试',date='2026-12-12')
        self.r=Round.objects.create(event=self.event,group='男子',name='预赛',discipline='AE',quota=6,basis='本场规程',phase='开始')
        self.a=Attempt.objects.create(round=self.r,sequence=1,bib='1',name='测试选手',unit='测试队',code='bFF',dd=3,ramp='1',status='收分中')
        self.judge=User.objects.create_user('replay-j4',is_staff=True)
        self.judge.groups.add(Group.objects.get_or_create(name='J4')[0]);self.client.force_login(self.judge)

    def test_judge_uses_one_page_dialog_and_canonical_replay_route(self):
        page=self.client.get('/',{'round':self.r.pk})
        self.assertEqual(page.context['replay_url'],f'/round/{self.r.pk}/viewer/')
        self.assertContains(page,'id="terminalReplay"')
        self.assertContains(page,'data-replay-open')
        self.assertNotContains(page,'target="_blank"')

    def test_standalone_replay_has_a_fixed_return_to_this_round(self):
        response=self.client.get(f'/round/{self.r.pk}/viewer/')
        self.assertContains(response,'返回评分')
        self.assertContains(response,f'href="/?round={self.r.pk}"')
        self.assertEqual(response['X-Frame-Options'],'SAMEORIGIN')
        self.assertIn('no-store',response['Cache-Control'])

    def test_embedded_replay_does_not_duplicate_return_bar(self):
        page=self.client.get(f'/round/{self.r.pk}/viewer/?embedded=1')
        self.assertNotContains(page,'返回评分')
        self.assertContains(page,'data-embedded="1"')

    def test_seat_scoped_return_never_falls_back_to_another_seat(self):
        client=Client();admin_client=Client();prefixes=[]
        for seat in ('J4','J5'):
            admin=User.objects.create_superuser('host-'+seat);admin_client.force_login(admin)
            response=admin_client.post(f'/event/{self.event.pk}/issue/',{'position':seat,'round':self.r.pk,'name':seat})
            self.assertEqual(response.status_code,302)
            device=Device.objects.get(event=self.event,position=seat)
            from .terminal_keys import code_for
            page=client.get('/'+code_for(device.entry_seed),follow=True)
            self.assertEqual(client.post(page.wsgi_request.path,{}).status_code,302)
            prefix=f'/terminal/{device.pk}';prefixes.append(prefix)
            page=client.get(prefix+f'/round/{self.r.pk}/viewer/')
            self.assertContains(page,f'href="{prefix}/?round={self.r.pk}"')
            self.assertContains(page,'返回评分')
        self.assertNotEqual(*prefixes)
        for seat,prefix in zip(('J4','J5'),prefixes):
            page=client.get(prefix+f'/round/{self.r.pk}/viewer/')
            self.assertContains(page,f'href="{prefix}/?round={self.r.pk}"')
            self.assertEqual(client.get(prefix+'/',{'round':self.r.pk}).context['job'],seat)

    def test_chief_has_a_return_to_chief_and_same_page_replay(self):
        chief=User.objects.create_user('replay-chief',is_staff=True);chief.groups.add(Group.objects.get_or_create(name='裁判长')[0]);self.client.force_login(chief)
        self.assertContains(self.client.get('/',{'round':self.r.pk}),'id="terminalReplay"')
        self.assertContains(self.client.get(f'/round/{self.r.pk}/viewer/'),'返回裁判长')

    def test_round_switch_preserves_embedded_mode_and_device_prefix(self):
        meeting=Meeting.objects.create(title='赛事');self.event.meeting=meeting;self.event.save()
        next_round=Round.objects.create(event=self.event,group='男子',name='决赛',discipline='AE',quota=0,basis='规程')
        meeting.live_round=next_round.pk;meeting.save()
        response=self.client.get(f'/round/{self.r.pk}/viewer/?embedded=1')
        self.assertRedirects(response,f'/round/{next_round.pk}/viewer/?embedded=1',fetch_redirect_response=False)

    def test_replay_stays_read_only_and_rejects_non_judging_roles(self):
        other=User.objects.create_user('replay-announcer',is_staff=True);other.groups.add(Group.objects.get_or_create(name='播报员')[0]);self.client.force_login(other)
        self.assertEqual(self.client.get(f'/round/{self.r.pk}/viewer/').status_code,403)

    def test_field_listener_serves_only_the_new_replay_assets(self):
        from django.test import override_settings
        with override_settings(ROOT_URLCONF='team_urls'):
            for name in ('terminal-replay.js','terminal-replay.css'):
                response=self.client.get('/static/competition/'+name)
                self.assertEqual(response.status_code,200)
                self.assertNotIn('text/html',response['Content-Type'])
            self.assertEqual(self.client.get('/static/competition/certificates.js').status_code,404)
