#!/bin/zsh
set -eu
cd -- "${0:A:h}/计分主机"
runtime="$HOME/Library/Application Support/AerialScoringHost"
port="${AE_HOST_PORT:-8473}"
replay_url="http://127.0.0.1:8475/scoring-replay"
desk_url="http://127.0.0.1:$port"
desk_ready() { curl -fsS --max-time 1 "$desk_url/admin/login/" >/dev/null 2>&1; }
replay_ready() { curl -fsS --max-time 2 "$replay_url/obs-status?event=health" 2>/dev/null | grep -q '"replayVersion":4'; }

if [[ "${1:-}" == --app ]]; then
  if desk_ready && replay_ready; then
    open "$desk_url/host/"
    exit 0
  fi
  if [[ ! -f "$runtime/offline/.installed" || ! -s "$runtime/secret" || ! -f "$runtime/db/PG_VERSION" ]]; then
    exec open -a Terminal "$PWD/../安装计分主机-macOS-arm64.command"
  fi
  log="$runtime/启动计分系统.log"
  AE_APP_SERVICE=1 nohup "$0" >"$log" 2>&1 </dev/null &
  service_pid=$!
  for retry in {1..120}; do
    if desk_ready && replay_ready; then
      open "$desk_url/host/"
      exit 0
    fi
    if ! kill -0 "$service_pid" 2>/dev/null; then
      result=0
      wait "$service_pid" || result=$?
      if [[ "$result" == 20 ]]; then
        exec open -a Terminal "${0:A}"
      elif [[ "$result" != 0 ]]; then
        break
      fi
    fi
    sleep 0.25
  done
  echo "请查看启动日志：$log" >&2
  tail -n 3 "$log" >&2
  exit 1
fi

if [[ -x "$runtime/offline/bin/python" ]]; then
  export PATH="$runtime/offline/bin:$PATH"
  py="$runtime/offline/bin/python"
else
  export PATH="/opt/homebrew/opt/postgresql@18/bin:/usr/local/opt/postgresql@18/bin:$PATH"
  py="$runtime/venv/bin/python"
fi
export PYTHONNOUSERSITE=1
if ! "$py" -I -c 'from importlib.metadata import version; assert version("pypdf")=="7.1.1"' >/dev/null 2>&1; then
  "$py" -I -m pip install --no-index --no-deps --disable-pip-version-check "$PWD/offline_wheels/pypdf-7.1.1-py3-none-any.whl"
fi
export AE_VIDEO_PATH="${AE_VIDEO_PATH:-$runtime/赛事回放数据}"

export PGHOST="$runtime" PGPORT=54483 PGDATABASE="${PGDATABASE:-aerial_competition}"
export DYLD_FALLBACK_LIBRARY_PATH="$runtime/offline/lib:$runtime/pdf-runtime/lib:/opt/homebrew/lib:/usr/local/lib:/usr/lib"
export AE_SECRET_KEY="$(cat "$runtime/secret")"
if ! pg_ctl -D "$runtime/db" status >/dev/null; then
  pg_ctl -D "$runtime/db" -l "$runtime/postgres.log" -o "-k '$runtime' -p 54483 -c listen_addresses=''" start
fi
"$py" manage.py migrate --noinput
if ! "$py" manage.py shell -c 'from django.contrib.auth.models import User;import sys;sys.exit(0 if User.objects.filter(is_superuser=True).exists() else 1)' >/dev/null; then
  if [[ -n "${AE_APP_SERVICE:-}" ]]; then exit 20; fi
  echo '首次启动，请设置主机管理员账号和密码。'
  "$py" manage.py createsuperuser
fi
ui_root="$PWD/../UI原型"
if curl -fsS --max-time 1 "$replay_url/state?event=health" >/dev/null 2>&1 &&
   ! curl -fsS --max-time 2 "$replay_url/obs-status?event=health" | grep -q '"replayVersion":4'; then
  if pgrep -x OBS >/dev/null || curl -fsS --max-time 1 "http://127.0.0.1:8473/admin/login/" >/dev/null 2>&1; then
    echo '本场结束后请退出 OBS，关闭旧计分主机的启动终端，再打开此启动文件。'
    exit 1
  fi
  old_pid=$(lsof -t -iTCP:8475 -sTCP:LISTEN)
  old_cmd=$(ps -p "$old_pid" -o comm=)
  if [[ "${old_cmd:t}" != node ]] ||
     ! lsof -a -p "$old_pid" -d cwd -Fn | grep -Fxq "n${ui_root:A}" ||
     ! curl -fsS "$replay_url/state?event=health" | "$py" -c 'import json,sys;s=json.load(sys.stdin);sys.exit(bool(s["cameraBusy"] or s["recording"]))'; then
    echo '旧回放服务仍在使用。请在本场结束后关闭旧服务，再启动新版。'
    exit 1
  fi
  kill -TERM "$old_pid"
  for retry in {1..30}; do kill -0 "$old_pid" 2>/dev/null || break; sleep 0.1; done
fi
if ! curl -fsS --max-time 1 "$replay_url/state?event=health" >/dev/null 2>&1; then
  if [[ -f "$ui_root/dist/client/index.next.html" ]]; then
    mv -f "$ui_root/dist/client/index.next.html" "$ui_root/dist/client/index.html"
  fi
  (cd "$ui_root" && exec node replay/host.mjs) >"$runtime/replay.log" 2>&1 &
fi
if desk_ready; then
  if [[ -z "${AE_APP_SERVICE:-}" ]]; then open "$desk_url/host/"; fi
  exit 0
fi
if [[ -z "${AE_APP_SERVICE:-}" ]]; then
  (for attempt in {1..50}; do if desk_ready && replay_ready; then open "$desk_url/host/"; break; fi; sleep 0.2; done) &
fi
exec "$py" venue_host.py "$port"
