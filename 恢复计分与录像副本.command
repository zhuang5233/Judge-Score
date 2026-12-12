#!/bin/zsh
set -eu
umask 077
runtime="$HOME/Library/Application Support/AerialScoringHost"
export PATH="$runtime/offline/bin:/opt/homebrew/opt/postgresql@18/bin:$PATH" PGHOST="$runtime" PGPORT=54483
archive="$(osascript -e 'POSIX path of (choose file with prompt "选择本机导出的受信任加密归档")')"
mountpoint=$(mktemp -d)
trap 'hdiutil detach "$mountpoint" >/dev/null 2>&1 || true; rmdir "$mountpoint" 2>/dev/null || true' EXIT
hdiutil attach -readonly -nobrowse -mountpoint "$mountpoint" "$archive"
(cd "$mountpoint" && shasum -a 256 -c manifest.sha256)
db="aerial_archive_$(date +%Y%m%d%H%M%S)_$$"
createdb "$db"
if ! pg_restore --single-transaction --exit-on-error --no-owner --no-privileges -d "$db" "$mountpoint/database.dump"; then
  dropdb "$db"
  exit 1
fi
video="${AE_VIDEO_PATH:-$runtime/赛事回放数据}"
mkdir -p "$video"
export AE_ARCHIVE_MEDIA="$mountpoint/video" AE_RESTORE_MEDIA="$video" AE_RESTORED_DB="$db"
"$runtime/offline/bin/python" "${0:A:h}/计分主机/restore_media.py"
hdiutil detach "$mountpoint" && rmdir "$mountpoint"
trap - EXIT
export PGDATABASE="$db" AE_HOST_PORT=8474
exec "${0:A:h}/启动空中技巧计分主机.command"
