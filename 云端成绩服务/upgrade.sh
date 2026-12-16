#!/usr/bin/env bash
set -euo pipefail
if [[ $EUID -ne 0 ]]; then
  echo '请使用 sudo bash upgrade.sh'
  exit 1
fi
bundle=$(cd -- "$(dirname -- "$0")" && pwd)
service_dir=/opt/yiwei-public
python="$service_dir/venv/bin/python"
source_file="$bundle/app/public_results/views.py"
target="$service_dir/app/public_results/views.py"
if [[ ! -x $python || ! -f $target || ! -f $source_file || ! -f /etc/yiwei-public/service.env ]]; then
  echo '需要完整升级包及现有一苇公网成绩服务'
  exit 1
fi
"$python" -c 'import sys; from pathlib import Path; p=Path(sys.argv[1]); compile(p.read_bytes(),str(p),"exec")' "$source_file"

backup=$(mktemp -d "$service_dir/backup-public-push.XXXXXX")
cp -p "$target" "$backup/views.py"
replace_view() {
  local pending
  pending=$(mktemp "$(dirname -- "$target")/.views.XXXXXX")
  install -m 644 "$1" "$pending"
  mv -f "$pending" "$target"
}
check_service() {
  "$python" - <<'PY'
import json
import time
import urllib.request
from pathlib import Path

settings = dict(line.split('=', 1) for line in Path('/etc/yiwei-public/service.env').read_text().splitlines() if '=' in line)
request = urllib.request.Request(
    'http://127.0.0.1:18690/live/api/check/',
    data=b'{}',
    headers={'Authorization': 'Bearer ' + settings['YIWEI_INGEST_TOKEN'], 'Content-Type': 'application/json'},
)
for _ in range(20):
    try:
        with urllib.request.urlopen(request, timeout=2) as response:
            result = json.load(response)
            if result['service'] == 'yiwei-public-1' and result['ok']:
                break
    except OSError:
        time.sleep(.25)
else:
    raise SystemExit('公网成绩服务健康检查失败')
PY
}
replace_view "$source_file"
if systemctl restart yiwei-public && check_service; then
  echo '公网成绩服务已更新，连接检查通过。'
else
  replace_view "$backup/views.py"
  systemctl restart yiwei-public
  echo '更新未通过连接检查，已恢复原服务代码。'
  exit 1
fi
