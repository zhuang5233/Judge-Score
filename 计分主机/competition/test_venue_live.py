import asyncio
import json

from django.contrib.auth.models import Group, User
from django.test import AsyncClient, TransactionTestCase

from .models import Attempt, Device, Event, Meeting, Record, Round


async def packet(stream):
    while True:
        message=(await asyncio.wait_for(anext(stream),timeout=1.5)).decode()
        data=next((line[6:] for line in message.splitlines() if line.startswith("data: ")),None)
        if data is not None:
            kind=next((line[7:] for line in message.splitlines() if line.startswith("event: ")),"message")
            return kind,json.loads(data)


class VenueLiveTests(TransactionTestCase):
    async def test_an_open_host_stream_receives_a_second_cursor(self):
        user=await User.objects.acreate_superuser("sse-host")
        event=await Event.objects.acreate(title="SSE",date="2026-12-16")
        stage=await Round.objects.acreate(event=event,name="决赛",group="男子",discipline="AE",quota=0,basis="测试")
        attempt=await Attempt.objects.acreate(round=stage,sequence=1,bib="1",name="测试选手",code="bFF",dd=3,ramp="1")
        client=AsyncClient()
        await client.aforce_login(user)
        response=await client.get(f"/live/{stage.pk}/")
        self.assertEqual(response.status_code,200)
        stream=aiter(response.streaming_content)
        try:
            self.assertEqual(await packet(stream),("message",0))
            record=await Record.objects.acreate(attempt=attempt,operator=user,note="activate · 开始")
            self.assertEqual(await packet(stream),("message",record.pk))
        finally:
            await stream.aclose()

    async def test_announcement_stream_filters_cards_and_follows_the_live_round(self):
        user=await User.objects.acreate_user("sse-announcer",is_staff=True)
        group,_=await Group.objects.aget_or_create(name="播报员")
        await user.groups.aadd(group)
        meeting=await Meeting.objects.acreate(title="SSE")
        event=await Event.objects.acreate(meeting=meeting,title="SSE",date="2026-12-16")
        stage=await Round.objects.acreate(event=event,name="预赛",group="男子",discipline="AE",quota=0,basis="测试")
        following=await Round.objects.acreate(event=event,name="决赛",group="男子",discipline="AE",quota=0,basis="测试")
        device=await Device.objects.acreate(event=event,account=user,position="播报员",paired=True)
        attempt=await Attempt.objects.acreate(round=stage,sequence=1,bib="1",name="测试选手",code="bFF",dd=3,ramp="1")
        client=AsyncClient()
        await client.aforce_login(user)
        response=await client.get(f"/live/{stage.pk}/?terminal=1")
        self.assertEqual(response.status_code,200)
        stream=aiter(response.streaming_content)
        try:
            self.assertEqual((await packet(stream))[1]["cursor"],0)
            await Record.objects.acreate(attempt=attempt,operator=user,note="裁判提交 J1 · 未公布")
            await Meeting.objects.filter(pk=meeting.pk).aupdate(live_round=following.pk)
            self.assertEqual(await packet(stream),
                             ("message",{"cursor":0,"round":following.pk,"operator":user.pk}))
            await User.objects.filter(pk=user.pk).aupdate(is_active=False)
            await Device.objects.filter(pk=device.pk).aupdate(paired=False)
            self.assertEqual(await packet(stream),("unpaired",1))
        finally:
            await stream.aclose()
