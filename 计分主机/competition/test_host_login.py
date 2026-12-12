from django.contrib.auth.models import Group, User
from django.test import TestCase


class HostEntryTests(TestCase):
    def test_judge_session_and_explicit_workspace_link(self):
        judge = User.objects.create_user("judge-test", password="test-only-judge", is_staff=True)
        judge.groups.add(Group.objects.get(name="J1"))
        admin = User.objects.create_superuser("host-test", password="test-only-host")
        self.client.force_login(judge)
        self.assertContains(self.client.get("/host/"), "管理员登录")
        destination = "/?page=entries"
        prompt = self.client.get(destination)
        self.assertRedirects(prompt, "/host/?next=/%3Fpage%3Dentries")
        rejected = self.client.post("/host/", {"username":judge.username, "password":"test-only-judge"})
        self.assertContains(rejected,"请使用主机管理员账号")
        self.assertEqual(self.client.session["_auth_user_id"], str(judge.pk))
        response = self.client.post(prompt.url, {"username":admin.username, "password":"test-only-host", "next":destination})
        self.assertRedirects(response, destination)
        self.assertEqual(self.client.session["_auth_user_id"], str(admin.pk))
        self.assertRedirects(self.client.get("/host/"), "/?page=desk")

    def test_signed_out_host_opens_admin_login_and_general_entry_accepts_seat(self):
        self.assertContains(self.client.get("/host/"), "管理员登录")
        self.assertRedirects(self.client.get("/"), "/admin/login/?next=/")
        self.assertContains(self.client.get("/?page=entries", follow=True), "管理员登录")
