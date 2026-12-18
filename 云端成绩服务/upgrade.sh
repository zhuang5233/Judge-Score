#!/usr/bin/env bash
set -euo pipefail
if [[ $EUID -ne 0 ]]; then
  echo '请使用 sudo bash upgrade.sh'
  exit 1
fi
bundle=$(cd -- "$(dirname -- "$0")" && pwd)
service_dir=/opt/yiwei-public
python="$service_dir/venv/bin/python"
app="$service_dir/app"
if [[ ! -x $python || ! -f $app/cloud_settings.py || ! -f $bundle/app/public_results/entries.py || ! -f /etc/yiwei-public/service.env ]]; then
  echo '需要完整升级包和已安装的一苇公网服务'
  exit 1
fi

set -a
source /etc/yiwei-public/service.env
set +a

backup=$(mktemp -d "$service_dir/backup-entries.XXXXXX")
stage=$(mktemp -d "$service_dir/stage-entries.XXXXXX")
chmod 755 "$stage"
cp -a "$bundle/app/." "$stage/"
cd "$stage"
runuser -u yiwei-public --preserve-environment -- "$python" manage.py check
check_service() {
  "$python" - <<'PY'
import json
import os
import time
from urllib.error import URLError
from urllib.request import Request, urlopen

base = 'http://127.0.0.1:18690'
checks = [
    (Request(base + '/live/api/check/', data=b'{}',
             headers={'Authorization': 'Bearer ' + os.environ['YIWEI_INGEST_TOKEN']}), 'ok'),
    (Request(base + '/live/api/entry/'), 'graphics_units'),
    (Request(base + '/live/api/entry/'), 'mixed_unit_teams'),
    (Request(base + '/live/api/entry/'), 'named_teams'),
]
for _ in range(30):
    try:
        for request, key in checks:
            with urlopen(request, timeout=2) as response:
                result = json.load(response)
                if result.get('service') != 'yiwei-public-1' or result.get(key) is not True:
                    raise ValueError('服务应答不匹配')
        font = Request(base + '/live/static/competition/graphics-fonts/SourceHanSansCN-VF.woff2', method='HEAD')
        with urlopen(font, timeout=3) as response:
            if response.headers.get_content_type() != 'font/woff2':
                raise ValueError('导播字体检查失败')
        stream = Request(base + '/live/api/entry/events/',
                         headers={'Authorization': 'Bearer ' + os.environ['YIWEI_INGEST_TOKEN']})
        with urlopen(stream, timeout=3) as response:
            if response.headers.get_content_type() != 'text/event-stream' or not response.readline().startswith((b':', b'data:')):
                raise ValueError('申报 SSE 连接失败')
        break
    except (URLError, OSError, ValueError):
        time.sleep(.25)
else:
    raise SystemExit('公网成绩或申报连接检查失败')
PY
}

rollback() {
  systemctl stop yiwei-public || true
  if [[ -d $backup/app ]]; then
    mv "$app" "$backup/failed-app" 2>/dev/null || true
    mv "$backup/app" "$app"
  fi
  systemctl start yiwei-public
  echo "升级未完成，原服务已恢复。升级备份在 $backup"
  exit 1
}

# Limit draining of long-lived streams, including on the first upgrade from an older unit.
install -d -m 755 /etc/systemd/system/yiwei-public.service.d
cat >/etc/systemd/system/yiwei-public.service.d/entry-sse.conf <<'UNIT'
[Service]
Environment=UVICORN_TIMEOUT_GRACEFUL_SHUTDOWN=4
TimeoutStopSec=15
UNIT
systemctl daemon-reload
systemctl stop yiwei-public
trap rollback ERR
"$python" - "$backup/scores.sqlite3" <<'PY'
import os
import sqlite3
import sys

os.umask(0o077)
source = sqlite3.connect(os.environ['YIWEI_CLOUD_DB'])
destination = sqlite3.connect(sys.argv[1])
try:
    source.backup(destination)
finally:
    destination.close()
    source.close()
PY
runuser -u yiwei-public --preserve-environment -- "$python" manage.py migrate --noinput
cd "$service_dir"
mv "$app" "$backup/app"
mv "$stage" "$app"
systemctl start yiwei-public
check_service
trap - ERR
echo '公网成绩与申报服务 v1.14.3 已更新，混团按队名报名、导播和申报 SSE 检查通过。'
