#!/bin/zsh
set -eu
cd -- "${0:A:h}/UI原型"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
base="http://127.0.0.1:4273"
ready() { curl -fsS --max-time 2 "$base/scoring-replay/state?event=launch" 2>/dev/null | grep -q '"master":true'; }
if ready; then open "$base/"; exit; fi
command -v node >/dev/null || { echo '请安装 Node.js 后再启动。'; exit 1; }
if [[ ! -f dist/client/index.html ]]; then npm run build; fi
node node_modules/vite/bin/vite.js preview --host 0.0.0.0 --port 4273 --strictPort &
app_pid=$!
trap 'kill "$app_pid" 2>/dev/null || true' EXIT
for n in {1..50}; do
  if ready; then open "$base/"; wait "$app_pid"; exit; fi
  kill -0 "$app_pid" 2>/dev/null || { echo '计分服务未能启动，请检查 4273 端口。'; exit 1; }
  sleep 0.2
done
echo '计分回放服务未能就绪。'
exit 1
