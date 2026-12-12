#!/bin/zsh
set -eu
export PATH="$HOME/Library/Application Support/AerialScoringHost/offline/bin:/opt/homebrew/opt/postgresql@18/bin:/usr/local/opt/postgresql@18/bin:$PATH"
export PGHOST="$HOME/Library/Application Support/AerialScoringHost" PGPORT=54483
source_file="$(osascript -e 'POSIX path of (choose file with prompt "选择本主机导出的可信数据库备份")')"
pg_restore --list "$source_file" >/dev/null
db="aerial_restored_$(date +%Y%m%d%H%M%S)_$$"
createdb "$db"
if ! pg_restore --single-transaction --exit-on-error --no-owner --no-privileges -d "$db" "$source_file"; then
  dropdb "$db"
  exit 1
fi
export PGDATABASE="$db" AE_HOST_PORT=8474
exec "${0:A:h}/启动空中技巧计分主机.command"
