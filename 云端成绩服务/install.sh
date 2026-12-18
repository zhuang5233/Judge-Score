#!/usr/bin/env bash
set -euo pipefail
if [[ ${EUID} -ne 0 ]]; then echo '请使用 sudo bash install.sh 域名'; exit 1; fi
domain=${1:?请指定已配置HTTPS的域名}
if [[ ! $domain =~ ^[A-Za-z0-9.-]+$ ]]; then echo '域名格式无效'; exit 1; fi
bundle=$(cd -- "$(dirname -- "$0")" && pwd)
if [[ ! -f $bundle/app/cloud_settings.py ]]; then echo '请先解压完整部署包'; exit 1; fi
has_domain() {
 python3 -c 'import re,sys; text=sys.stdin.read(); domain=sys.argv[1]; names=re.findall(r"(?m)^[ \t]*server_name\s+([^;]+);",text); sys.exit(0 if any(domain in row.split() for row in names) else 1)' "$domain"
}
nginx_pid=""
nginx_container=${2:-}
if [[ -z $nginx_container ]] && command -v docker >/dev/null 2>&1; then
 while read -r candidate candidate_pid candidate_network; do
  if [[ $candidate_network != host ]]; then continue; fi
  if docker exec "$candidate" nginx -T 2>/dev/null | has_domain; then
   if [[ -n $nginx_container ]]; then echo '多套host容器包含该域名，请在命令最后指定实际入口容器名'; exit 1; fi
   nginx_container=$candidate
  fi
 done < <(docker ps -q | xargs -r docker inspect --format '{{.Id}} {{.State.Pid}} {{.HostConfig.NetworkMode}}')
fi
if [[ -n $nginx_container ]]; then
 nginx_pid=$(docker inspect --type container "$nginx_container" --format '{{.State.Pid}}')
else
 # Ignore nginx processes from staging or other isolated network namespaces.
 host_network=$(readlink /proc/1/ns/net)
 for candidate_pid in $(pgrep -x nginx); do
  if [[ $(readlink "/proc/$candidate_pid/ns/net") != "$host_network" ]]; then continue; fi
  candidate_command=$(ps -p "$candidate_pid" -o args=)
  if [[ $candidate_command == *"nginx: master process"* ]]; then nginx_pid=$candidate_pid; break; fi
 done
 if [[ -z $nginx_pid ]]; then echo '未定位到宿主网络的Nginx入口，未修改网站'; exit 1; fi
fi
if [[ -n $nginx_container ]]; then
 if [[ $(docker inspect "$nginx_container" --format '{{.HostConfig.NetworkMode}}') != host ]]; then
  echo '现有Nginx容器不是host网络，未修改。需要先核对宿主机转发方式。'; exit 1
 fi
 nginx_command=(docker exec "$nginx_container" nginx)
 mounts_file=$(mktemp)
 docker inspect "$nginx_container" --format '{{json .Mounts}}' > "$mounts_file"
 export YIWEI_NGINX_MOUNTS="$mounts_file"
else
 nginx_bin=$(readlink -f "/proc/$nginx_pid/exe")
 if [[ ! -x $nginx_bin ]]; then echo '未定位到现有Nginx执行环境，未修改网站'; exit 1; fi
 nginx_command=("$nginx_bin")
fi
nginx_args=()
master_command=$(ps -p "$nginx_pid" -o args=)
if [[ $master_command =~ [[:space:]]-c[[:space:]]([^[:space:]]+) ]]; then nginx_args=(-c "${BASH_REMATCH[1]}"); fi
nginx_dump=$(mktemp)
"${nginx_command[@]}" -T "${nginx_args[@]}" >"$nginx_dump" 2>&1
# Preflight only: locate the existing domain before installing or changing services.
python3 "$bundle/nginx_routes.py" "$nginx_dump" "$domain" check
echo "已确认Nginx入口：${nginx_container:-宿主机}，PID=$nginx_pid"
if ! id yiwei-public >/dev/null 2>&1; then useradd --system --home /var/lib/yiwei-public --shell /usr/sbin/nologin yiwei-public; fi
install -d -o yiwei-public -g yiwei-public -m 750 /var/lib/yiwei-public
install -d -m 755 /opt/yiwei-public /etc/yiwei-public
if [[ ! -x /opt/yiwei-public/venv/bin/python ]]; then
 if ! python3 -m venv /opt/yiwei-public/venv; then
  apt-get update
  apt-get install -y python3-venv
  python3 -m venv /opt/yiwei-public/venv
 fi
fi
if [[ -d /opt/yiwei-public/app ]]; then cp -a /opt/yiwei-public/app "/opt/yiwei-public/backup-$(date +%Y%m%d-%H%M%S)"; fi
cp -a "$bundle/app/." /opt/yiwei-public/app/
/opt/yiwei-public/venv/bin/python -m pip install --no-index --find-links "$bundle/wheels" --disable-pip-version-check -r "$bundle/requirements.txt"
if [[ ! -f /etc/yiwei-public/service.env ]]; then
 python3 - "$domain" <<'PY'
import os,secrets,sys
from pathlib import Path
p=Path('/etc/yiwei-public/service.env')
p.write_text('DJANGO_SETTINGS_MODULE=cloud_settings\nYIWEI_CLOUD_DB=/var/lib/yiwei-public/scores.sqlite3\nYIWEI_CLOUD_SECRET='+secrets.token_urlsafe(48)+'\nYIWEI_INGEST_TOKEN='+secrets.token_urlsafe(32)+'\nYIWEI_HOSTS='+sys.argv[1]+',127.0.0.1,localhost\n')
p.chmod(0o640);os.chown(p,0,__import__('grp').getgrnam('yiwei-public').gr_gid)
PY
fi
set -a
source /etc/yiwei-public/service.env
set +a
cd /opt/yiwei-public/app
runuser -u yiwei-public --preserve-environment -- /opt/yiwei-public/venv/bin/python manage.py migrate --noinput
if ! systemctl is-active --quiet yiwei-public; then
 if ss -lnt | awk '{print $4}' | grep -Eq '(^|:)18690$'; then echo '18690端口已被其他服务占用，未改动现有网站'; exit 1; fi
fi
cat > /etc/systemd/system/yiwei-public.service <<'UNIT'
[Unit]
Description=YIWEI public results mirror
After=network.target
[Service]
User=yiwei-public
Group=yiwei-public
WorkingDirectory=/opt/yiwei-public/app
EnvironmentFile=/etc/yiwei-public/service.env
Environment=UVICORN_TIMEOUT_GRACEFUL_SHUTDOWN=4
TimeoutStopSec=15
ExecStart=/opt/yiwei-public/venv/bin/uvicorn asgi:application --host 127.0.0.1 --port 18690 --workers 1 --no-proxy-headers --no-access-log
Restart=on-failure
RestartSec=3
UMask=0027
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/var/lib/yiwei-public
[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable yiwei-public
systemctl restart yiwei-public
for attempt in {1..40}; do
 if curl -fsS --max-time 1 -X POST -H "Authorization: Bearer $YIWEI_INGEST_TOKEN" http://127.0.0.1:18690/live/api/check/ >/dev/null; then break; fi
 sleep .25
done
curl -fsS --max-time 3 -X POST -H "Authorization: Bearer $YIWEI_INGEST_TOKEN" http://127.0.0.1:18690/live/api/check/ >/dev/null
cat > /etc/yiwei-public/nginx-live.conf <<'NGINX'
location = /live { return 302 /live/; }
location ^~ /live/ {
    proxy_pass http://127.0.0.1:18690;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_http_version 1.1;
    proxy_set_header Connection "";
    proxy_buffering off;
    proxy_cache off;
    proxy_read_timeout 75s;
    client_max_body_size 8m;
}
NGINX
python3 "$bundle/nginx_routes.py" "$nginx_dump" "$domain" install
if ! "${nginx_command[@]}" -t "${nginx_args[@]}"; then
 python3 "$bundle/nginx_routes.py" "$nginx_dump" "$domain" rollback
 echo 'Nginx验证未通过，已恢复原配置；计分云服务仅在本机端口运行'
 exit 1
fi
"${nginx_command[@]}" -s reload "${nginx_args[@]}"
python3 - "$domain" <<'PY'
import sys,urllib.request
from pathlib import Path
values=dict(line.split('=',1) for line in Path('/etc/yiwei-public/service.env').read_text().splitlines())
request=urllib.request.Request('https://'+sys.argv[1]+'/live/api/check/',data=b'{}',headers={'Authorization':'Bearer '+values['YIWEI_INGEST_TOKEN'],'Content-Type':'application/json'})
with urllib.request.urlopen(request,timeout=10) as response:
 assert response.status==200
p=Path('/etc/yiwei-public/connection.txt')
p.write_text('服务器地址：https://'+sys.argv[1]+'\n连接密钥：'+values['YIWEI_INGEST_TOKEN']+'\n')
p.chmod(0o600)
print('公网成绩服务已安装并通过HTTPS连接检查。')
print('在服务器执行 sudo cat /etc/yiwei-public/connection.txt，将地址和密钥填写到计分软件的设备页。请勿把密钥发到聊天中。')
PY
rm -f "$nginx_dump"
