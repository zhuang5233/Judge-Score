from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.views import LoginView, redirect_to_login
from django.core.exceptions import ValidationError
from django.shortcuts import redirect

from .views import desk
from .printing import secretary_device, station


class HostAuthenticationForm(AuthenticationForm):
    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not (user.is_superuser and user.is_staff):
            raise ValidationError("这是裁判或查看岗位账号，请使用主机管理员账号。", code="not_host")


class HostLogin(LoginView):
    template_name = "competition/login.html"
    authentication_form = HostAuthenticationForm
    next_page = "/?page=desk"
    extra_context = {"host_login": True}

    def get(self, request, *args, **kwargs):
        if request.user.is_superuser and request.user.is_staff:
            return redirect(self.get_success_url())
        return super().get(request, *args, **kwargs)


def workspace_entry(request):
    if secretary_device(request.user):
        return station(request)
    # Explicit workspace links must keep their destination when opened in a seat session.
    if "page" in request.GET and not (request.user.is_superuser and request.user.is_staff):
        return redirect_to_login(request.get_full_path(), login_url="/host/")
    return desk(request)
