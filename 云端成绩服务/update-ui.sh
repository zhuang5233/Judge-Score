#!/usr/bin/env bash
set -euo pipefail
if [[ $EUID -ne 0 ]]; then echo '请使用 sudo bash update.sh'; exit 1; fi
bundle=$(cd -- "$(dirname -- "$0")" && pwd)
app=/opt/yiwei-public/app
if [[ ! -f $app/cloud_settings.py ]]; then echo '未找到现有一苇公网成绩服务，未修改'; exit 1; fi
systemctl is-active --quiet yiwei-public
backup="/opt/yiwei-public/ui-backup-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$backup"
while IFS= read -r name; do
 test -f "$bundle/app/$name"
 mkdir -p "$backup/$(dirname -- "$name")"
 cp -a "$app/$name" "$backup/$name"
 cp "$bundle/app/$name" "$app/$name"
done < "$bundle/files.txt"
systemctl restart yiwei-public
systemctl is-active --quiet yiwei-public
while IFS= read -r name; do cmp -s "$bundle/app/$name" "$app/$name"; done < "$bundle/files.txt"
echo "观众页面已更新，原文件备份在 $backup"
