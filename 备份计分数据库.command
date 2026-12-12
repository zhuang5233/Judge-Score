#!/bin/zsh
set -eu
umask 077
export PATH="$HOME/Library/Application Support/AerialScoringHost/offline/bin:/opt/homebrew/opt/postgresql@18/bin:/usr/local/opt/postgresql@18/bin:$PATH"
export PGHOST="$HOME/Library/Application Support/AerialScoringHost" PGPORT=54483
target="$(osascript -e 'POSIX path of (choose folder with prompt "选择计分数据库备份位置")')"
file="$(mktemp "$target/空中技巧-$(date +%Y%m%d-%H%M%S)-XXXXXXXX")"
trap 'rm -f "$file"' EXIT
pg_dump -Fc --no-owner -d aerial_competition -f "$file"
pg_restore --list "$file" >/dev/null
mv "$file" "$file.dump"
open -R "$file.dump"
