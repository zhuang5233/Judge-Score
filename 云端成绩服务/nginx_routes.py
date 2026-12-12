"""Add the public route to a persistent native or host-network-container config."""
import json
import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

source,domain,mode=sys.argv[1:]
manifest=Path('/etc/yiwei-public/nginx-change.json')
if mode=='rollback':
    for row in json.loads(manifest.read_text()):shutil.copy2(row['backup'],row['path'])
    raise SystemExit(0)
mounts=json.loads(Path(os.environ['YIWEI_NGINX_MOUNTS']).read_text()) if os.getenv('YIWEI_NGINX_MOUNTS') else None

def storage_path(name):
    if mounts is None:return Path(name)
    matches=[m for m in mounts if name==m['Destination'] or name.startswith(m['Destination'].rstrip('/')+'/')]
    if not matches:raise SystemExit('域名配置未使用持久挂载，未修改容器。请先确认现有网站配置位置。')
    mount=max(matches,key=lambda m:len(m['Destination']))
    if mount['Type'] not in ('bind','volume') or not mount['Source'].startswith('/'):
        raise SystemExit('该域名配置未持久保存，未修改网站。')
    return Path(mount['Source'])/name[len(mount['Destination']):].lstrip('/') if name!=mount['Destination'] else Path(mount['Source'])

files={};current=None
for line in Path(source).read_text().splitlines(keepends=True):
    match=re.match(r'# configuration file (.+):\s*$',line)
    if match:current=match[1];files[current]=''
    elif current:files[current]+=line

def https_names(text):
    # Server blocks are siblings; locations cannot contain server_name directives.
    starts=list(re.finditer(r'(?m)^[ \t]*server\s*\{',text))
    names=re.compile(r'(?m)^[ \t]*server_name\s+([^;]+);')
    for index,start in enumerate(starts):
        end=starts[index+1].start() if index+1<len(starts) else len(text)
        section=text[start.end():end]
        if re.search(r'(?m)^[ \t]*listen\s+[^;\n]*\b443\b[^;\n]*\bssl\b[^;]*;',section):
            yield from names.finditer(text,start.end(),end)

marker='# YIWEI PUBLIC BEGIN'
changes=[]
found=False
for name,text in files.items():
    matches=https_names(text)
    if not any(domain in m[1].split() for m in matches):continue
    found=True
    path=storage_path(name)
    original=path.read_text()
    if marker not in original and re.search(r'location\s+(?:[=~^*]+\s+)?/live(?:[/\s{])',original):
        raise SystemExit('该域名已有/live路由，未更改配置。请先核对现有用途。')
    if mode=='check':continue
    block=marker+'\n'+Path('/etc/yiwei-public/nginx-live.conf').read_text()+'# YIWEI PUBLIC END'
    if marker in original:
        replacement=re.sub(r'# YIWEI PUBLIC BEGIN.*?# YIWEI PUBLIC END',lambda match:block,original,flags=re.S)
    else:
        replacement=original
        for match in reversed(list(https_names(original))):
            if domain in match[1].split():replacement=replacement[:match.end()]+'\n'+block+replacement[match.end():]
    if replacement!=original:changes.append((path,replacement))
if not found:raise SystemExit('当前Nginx未找到指定域名的HTTPS 443配置，未更改网站。')
if mode=='check':
    print('已找到域名的持久配置，仅增加独立/live路径。');raise SystemExit(0)
if mode!='install':raise SystemExit('未知操作')
backup=Path('/etc/yiwei-public/nginx-backup-'+datetime.now().strftime('%Y%m%d-%H%M%S'));backup.mkdir(parents=True,exist_ok=True)
rows=[]
for number,(path,text) in enumerate(changes):
    saved=backup/str(number);shutil.copy2(path,saved)
    rows.append({'path':str(path),'backup':str(saved)})
    # Keep the inode so existing Docker bind mounts see the update.
    path.write_text(text)
manifest.write_text(json.dumps(rows));manifest.chmod(0o600)
