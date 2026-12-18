from datetime import date
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase

from .models import Declaration, Event, Meeting, OnlineEntry, OnlineEntryReceipt, Registration, Round
from .online_entries import apply, digest


class OnlineEntryTests(TestCase):
    def setUp(self):
        meeting = Meeting.objects.create(title="测试赛事")
        self.admin = get_user_model().objects.create_superuser("entry-admin")
        self.event = Event.objects.create(meeting=meeting, title="个人赛", date=date(2026, 12, 16))
        self.round = Round.objects.create(event=self.event, name="首轮", group="女子", discipline="AE", jumps=2, quota=0)
        self.other = Event.objects.create(meeting=meeting, title="另一场个人赛", date=date(2026, 12, 16))
        self.other_round = Round.objects.create(event=self.other, name="首轮", group="女子", discipline="AE", quota=0)
        self.row = Registration.objects.create(event=self.event, group=self.round.group, discipline="AE", code="test",
                                               unit="甲队", name="选手甲", sex="女", bib="4", status="已确认")
        self.entry = OnlineEntry.objects.create(event=self.event, operator=self.admin, enabled=True, generation=1,
                                              grants={"甲队": "key-a", "乙队": "key-b"})

    def submit(self, stage, unit, revision="0", jump="2", code="bFF", operation=None):
        command = dict(id=str(operation or uuid4()), generation=1, grant=digest(unit), fields=dict(
            stage=str(stage.pk), op="motion", row=str(self.row.pk), jump=jump, revision=revision, code=code, ramp="2"))
        apply(self.entry.pk, command)
        return OnlineEntryReceipt.objects.get(operation=command["id"]).error

    def test_competition_and_unit_are_checked_at_venue(self):
        self.assertIn("本场比赛", self.submit(self.other_round, "key-a", jump="1"))
        self.assertIn("无权", self.submit(self.round, "key-b"))
        self.assertFalse(Declaration.objects.exists())
        self.assertFalse(self.submit(self.round, "key-a"))
        self.assertEqual(Declaration.objects.get().jump, 2)

    def test_duplicate_and_stale_submissions_and_closure(self):
        operation = uuid4()
        self.assertFalse(self.submit(self.round, "key-a", operation=operation))
        self.assertFalse(self.submit(self.round, "key-a", operation=operation))
        self.assertEqual(Declaration.objects.get().revision, 1)
        self.assertIn("已经变更", self.submit(self.round, "key-a"))
        self.entry.enabled = False
        self.entry.save(update_fields=["enabled"])
        self.assertIn("停止", self.submit(self.round, "key-a", revision="1"))
        self.assertEqual(Declaration.objects.get().revision, 1)

    def test_sync_returns_receipt_in_same_cycle(self):
        from unittest.mock import patch
        from .online_entries import sync
        command = dict(id=str(uuid4()), generation=1, grant=digest("key-a"), fields=dict(
            stage=str(self.round.pk), op="motion", row=str(self.row.pk), jump="1", revision="0", code="bFF", ramp="2"))
        with patch("competition.cloud_publish.call", side_effect=[
                dict(generation=1, queue=[command]), dict(generation=1, queue=[])]) as call:
            sync(None, self.entry)
        self.assertEqual(call.call_count, 2)
        self.assertEqual(call.call_args.args[2]["receipts"], {command["id"]: ""})
        self.assertTrue(OnlineEntryReceipt.objects.get().acknowledged)
