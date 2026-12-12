import os,runpy,sys,tempfile,json
from pathlib import Path
from unittest.mock import patch
RealPath=type(Path())
script=str(Path(__file__).with_name('nginx_routes.py'))
with tempfile.TemporaryDirectory() as folder:
 root=Path(folder);conf=root/'site.conf';dump=root/'nginx.txt';config=root/'config';config.mkdir()
 original='server {\n listen 443 ssl;\n server_name snowbaby-sports.online;\n location / { proxy_pass http://127.0.0.1:20880; }\n}\n'
 conf.write_text(original);(config/'nginx-live.conf').write_text('location /live/ { proxy_pass http://127.0.0.1:18690; }\n')
 def mapped(name):
  raw=str(name)
  return config/raw.removeprefix('/etc/yiwei-public/').lstrip('/') if raw.startswith('/etc/yiwei-public/') else RealPath(name)
 def invoke(mode,text=None,domain='snowbaby-sports.online'):
  dump.write_text('# configuration file '+str(conf)+':\n'+(conf.read_text() if text is None else text))
  with patch('pathlib.Path',side_effect=mapped),patch.object(sys,'argv',[script,str(dump),domain,mode]):
   try:runpy.run_path(script,run_name='__main__')
   except SystemExit as e:
    if e.code not in (None,0):raise
 invoke('check');assert conf.read_text()==original
 inode=conf.stat().st_ino;invoke('install');assert conf.stat().st_ino==inode
 assert conf.read_text().count('# YIWEI PUBLIC BEGIN')==1
 invoke('rollback');assert conf.read_text()==original
 invoke('install');once=conf.read_text();invoke('install');assert conf.read_text()==once
 try:invoke('check',domain='other.example.com')
 except SystemExit:pass
 else:raise AssertionError('未拒绝未知域名')
 conf.write_text(original.replace('location / {','location /live/ {'))
 try:invoke('check')
 except SystemExit:pass
 else:raise AssertionError('未拒绝已有live路由')
 conf.write_text(original)
 http='server {\n listen 80;\n server_name snowbaby-sports.online api.snowbaby-sports.online identity.snowbaby-sports.online;\n location / { return 308 https://$host$request_uri; }\n}\n'
 api='server {\n listen 443 ssl;\n server_name api.snowbaby-sports.online;\n location / { proxy_pass http://identity; }\n}\n'
 conf.write_text(http+original+api);invoke('install')
 updated=conf.read_text();assert updated.startswith(http);assert updated.endswith(api)
 assert updated.count('# YIWEI PUBLIC BEGIN')==1
 mounts=root/'mounts.json';mounts.write_text(json.dumps([{'Type':'bind','Source':str(root),'Destination':'/etc/nginx/conf.d','RW':False}]))
 dump.write_text('# configuration file /etc/nginx/conf.d/site.conf:\n'+updated)
 with patch.dict(os.environ,{'YIWEI_NGINX_MOUNTS':str(mounts)}),patch('pathlib.Path',side_effect=mapped),patch.object(sys,'argv',[script,str(dump),'snowbaby-sports.online','check']):
  try:runpy.run_path(script,run_name='__main__')
  except SystemExit as e:assert e.code in (0,None),e
print('Nginx域名定位、仅增加live路径、保留inode、重复安装、回滚与冲突拒绝核对通过')
