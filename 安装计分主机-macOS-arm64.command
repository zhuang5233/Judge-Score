#!/bin/zsh
set -eu
umask 077
cd -- "${0:A:h}"
[[ "$(uname -m)" == arm64 ]] || { echo '此包适用于 Apple 芯片 Mac'; exit 1; }
runtime="$HOME/Library/Application Support/AerialScoringHost"
mkdir -p "$runtime"
if [[ ! -f "$runtime/offline/.installed" ]]; then
  if [[ -e "$runtime/offline" ]]; then echo '已有未完成的安装目录，请先保留诊断现场。'; exit 1; fi
  shasum -a 256 -c runtime.sha256
  mkdir "$runtime/offline"
  tar -xzf macOS-arm64-runtime.tar.gz -C "$runtime/offline"
  "$runtime/offline/bin/python" "$runtime/offline/bin/conda-unpack"
  touch "$runtime/offline/.installed"
fi
export PATH="$runtime/offline/bin:$PATH"
[[ -s "$runtime/secret" ]] || python -c 'import secrets;print(secrets.token_urlsafe(48))' > "$runtime/secret"
if [[ ! -f "$runtime/db/PG_VERSION" ]]; then
  initdb -D "$runtime/db" --locale=C -E UTF8
fi
export PGHOST="$runtime" PGPORT=54483
if ! pg_ctl -D "$runtime/db" status >/dev/null; then
  pg_ctl -D "$runtime/db" -l "$runtime/postgres.log" -o "-k '$runtime' -p 54483 -c listen_addresses=''" start
fi
if [[ "$(psql -d postgres -Atc "select count(*) from pg_database where datname='aerial_competition'")" == 0 ]]; then createdb aerial_competition; fi
exec ./启动空中技巧计分主机.command
