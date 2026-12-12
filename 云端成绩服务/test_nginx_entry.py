import os
import subprocess
import tempfile
from pathlib import Path

root=Path(__file__).parent
source=(root/'install.sh').read_text()
selection=source[source.index('has_domain() {'):source.index('nginx_args=()')]
with tempfile.TemporaryDirectory() as folder:
    directory=Path(folder)
    docker=directory/'docker'
    docker.write_text('''#!/usr/bin/env python3
import os,sys
args=sys.argv[1:]
rows={'staging':('343494','bridge'),'production':('130649','host'),'other':('581406','host')}
if args[0]=='ps':
 print('' if os.getenv('TEST_NATIVE') else '\\n'.join(rows))
elif args[0]=='inspect':
 fmt=args[args.index('--format')+1]
 if fmt=='{{.Id}} {{.State.Pid}} {{.HostConfig.NetworkMode}}':
  for key,value in rows.items():print(key,*value)
 elif fmt=='{{.State.Pid}}':print(rows[args[args.index('--type')+2]][0])
 elif fmt=='{{.HostConfig.NetworkMode}}':print(rows[args[1]][1])
 elif fmt=='{{json .Mounts}}':print('[]')
elif args[0]=='exec':
 domain='snowbaby-sports.online' if args[1]!='other' or os.getenv('TEST_DUPLICATE') else 'other.example.com'
 print('server {\\n listen 443 ssl;\\n server_name '+domain+';\\n}')
''')
    (directory/'pgrep').write_text('#!/bin/sh\nprintf "343494\\n130649\\n"\n')
    (directory/'ps').write_text('#!/bin/sh\nprintf "nginx: master process nginx\\n"\n')
    (directory/'readlink').write_text('''#!/bin/sh
if [ "$1" = -f ]; then printf '/bin/sh\\n'; elif [ "$1" = /proc/343494/ns/net ]; then printf 'net:staging\\n'; else printf 'net:host\\n'; fi
''')
    # macOS xargs lacks GNU -r; this adapter preserves the Linux no-input behavior.
    (directory/'xargs').write_text('''#!/usr/bin/env python3
import subprocess,sys
args=sys.argv[1:]
if args[0]=='-r':args=args[1:]
items=sys.stdin.read().split()
if items:raise SystemExit(subprocess.run(args+items).returncode)
''')
    for p in directory.iterdir():p.chmod(0o755)
    env={**os.environ,'PATH':str(directory)+':'+os.environ['PATH']}
    runner='set -euo pipefail\ndomain=snowbaby-sports.online\n'+selection+'\nprintf "selected=%s pid=%s\\n" "$nginx_container" "$nginx_pid"\n'
    def run(args=(),**values):return subprocess.run(['bash','-c',runner,'test',*args],env={**env,**values},capture_output=True,text=True)
    result=run();assert result.returncode==0,result.stderr
    assert 'selected=production pid=130649' in result.stdout,result.stdout
    result=run(('snowbaby-sports.online','production'));assert result.returncode==0,result.stderr
    result=run(('snowbaby-sports.online','staging'));assert result.returncode!=0
    result=run(TEST_DUPLICATE='1');assert result.returncode!=0 and '多套host容器' in result.stdout
    result=run(TEST_NATIVE='1');assert result.returncode==0,result.stderr
    assert 'selected= pid=130649' in result.stdout,result.stdout
print('Nginx入口5项通过：忽略旧测试容器、按域名选择生产入口、显式选择、歧义拒绝、宿主网络筛选')
