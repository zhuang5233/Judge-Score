#!/bin/zsh
set -eu
umask 077
runtime="$HOME/Library/Application Support/AerialScoringHost"
export PATH="$runtime/offline/bin:/opt/homebrew/opt/postgresql@18/bin:$PATH" PGHOST="$runtime" PGPORT=54483
target="$(osascript -e 'POSIX path of (choose folder with prompt "选择加密备份的保存位置")')"
staging=$(mktemp -d)
trap 'rm -rf "$staging"' EXIT
payload="$staging/archive"
mkdir -p "$payload/video"
echo '请先结束本场录制并暂停赛务写入。按回车后开始备份。'
read -r
pg_dump -Fc --no-owner -f "$payload/database.dump" aerial_competition
pg_restore --list "$payload/database.dump" >/dev/null
video="${AE_VIDEO_PATH:-$runtime/赛事回放数据}"
if [[ -d "$video" ]]; then
  rsync -rt --exclude='*.part' --exclude='*.upload' "$video/" "$payload/video/"
fi
(cd "$payload" && find database.dump video -type f -exec shasum -a 256 {} + > manifest.sha256)
name="计分与录像-$(date +%Y%m%d-%H%M%S)-$$.dmg"
echo '输入归档密码并独立保管。'
hdiutil create -encryption AES-256 -format UDZO -volname 计分与录像备份 -srcfolder "$payload" "$target/$name"
hdiutil verify "$target/$name"
open -R "$target/$name"
