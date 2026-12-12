import ipaddress
import json
import platform
import re
import subprocess
from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpResponse
from django.shortcuts import redirect
from django.views.decorators.http import require_POST
from .models import HostNetwork


def interfaces():
    system=platform.system()
    command=["ifconfig","-a"] if system=="Darwin" else (["ip","-j","-4","addr"] if system=="Linux" else ["powershell","-NoProfile","-Command","Get-NetIPAddress -AddressFamily IPv4 | Select InterfaceAlias,IPAddress | ConvertTo-Json"])
    output=subprocess.run(command,capture_output=True,text=True,check=True,timeout=4).stdout
    rows=[]
    if system=="Darwin":
        name=None
        for line in output.splitlines():
            if line and not line[0].isspace():name=line.split(":",1)[0]
            match=re.search(r"\binet (\d+\.\d+\.\d+\.\d+)\b",line)
            if match:rows.append((name,match[1]))
    elif system=="Linux":
        rows=[(row["ifname"],address["local"]) for row in json.loads(output) for address in row["addr_info"] if address["family"]=="inet"]
    else:
        data=json.loads(output)
        rows=[(row["InterfaceAlias"],row["IPAddress"]) for row in (data if isinstance(data,list) else [data])]
    return [dict(name=name,address=address) for name,address in rows if not ipaddress.ip_address(address).is_loopback and not ipaddress.ip_address(address).is_link_local]


@staff_member_required
@require_POST
def save(request):
    if not request.user.is_superuser:return HttpResponse(status=403)
    address=request.POST.get("address","")
    if address and address not in {row["address"] for row in interfaces()}:
        return HttpResponse("该网卡尚未连接，请接上比赛网络后重新选择。",status=400)
    HostNetwork.objects.update_or_create(pk=1,defaults={"address":address or None})
    return redirect("/?page=network&round="+request.POST["round"])
