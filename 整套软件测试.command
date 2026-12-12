#!/bin/zsh
set -eu
role=$(osascript -e 'set r to choose from list {"管理员控制台","J1","J2","J3","J4","J5","J6","J7","裁判长","播报员"} with prompt "选择测试岗位。可重复打开，各岗位独立登录。" default items {"管理员控制台"}' -e 'if r is false then return ""' -e 'return item 1 of r')
[[ -n "$role" ]] || exit 0
if ! curl -fsS --max-time 2 -o /dev/null http://127.0.0.1:8473/admin/login/; then
  open -a Terminal "${0:A:h}/启动空中技巧计分主机.command"
  for retry in {1..60}; do curl -fsS -o /dev/null http://127.0.0.1:8473/admin/login/ && break; sleep .5; done
fi
if [[ "$role" == "管理员控制台" ]]; then open 'http://127.0.0.1:8473/host/'; exit; fi
open -na 'Google Chrome' --args --no-first-run --no-default-browser-check --user-data-dir="$HOME/Library/Application Support/AerialScoringHost/测试岗位/QA-20261122/$role" 'http://127.0.0.1:8473/'
