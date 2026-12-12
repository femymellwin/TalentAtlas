"""On-VM initialization using legacy administrative credentials only in child memory.
Runtime uses a separate scoped account from EnvironmentFile. Never serve HTTP with owner credentials.
"""
import argparse, json, os, subprocess, sys
from pathlib import Path
from urllib.parse import quote
p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=['migrate','import','test']);p.add_argument('--test-filter');a=p.parse_args()
root=Path(__file__).resolve().parent.parent
for line in Path('/mnt/data/talentatlas/.env').read_text().splitlines():
 if '=' in line and not line.startswith('#'):
  k,v=line.split('=',1);os.environ[k]=v
php='''<?php define('BASEPATH','/var/www/html/ResumeSearchEngineV1/system/');define('APPPATH','/var/www/html/ResumeSearchEngineV1/application/');define('ENVIRONMENT','production');require APPPATH.'config/database.php';$a=$db[$active_group];echo json_encode(array('host'=>$a['hostname'],'user'=>$a['username'],'password'=>$a['password']));'''
c=json.loads(subprocess.check_output(['php'],input=php.encode()))
target='talent_atlas_v1_test' if a.action=='test' else 'talent_atlas_v1'
os.environ['DATABASE_URL']='mysql+pymysql://'+quote(c['user'],safe='')+':'+quote(c['password'],safe='')+'@'+c['host']+'/'+target+'?charset=utf8mb4'
os.chdir(root)
if a.action=='migrate':cmd=[sys.executable,'-m','alembic','upgrade','head']
elif a.action=='import':cmd=[sys.executable,'-m','scripts.import_legacy_snapshot','--snapshot','/mnt/data/talentatlas/legacy-export.json','--resumes','/var/www/html/ResumeSearchEngineV1/storage/resumes','--report','/mnt/data/talentatlas/reconciliation.json']
else:
 os.environ.update(TESTING='true',APP_ENV='development',ROOT_PATH='',BASE_URL='http://testserver',ALLOWED_HOSTS='testserver,localhost,127.0.0.1',MALWARE_SCAN_REQUIRED='false',REQUIRE_ADMIN_MFA='false')
 cmd=[sys.executable,'-m','pytest','-q','-p','no:cacheprovider','--basetemp=/mnt/data/talentatlas/test-tmp']
if a.action=="test" and a.test_filter: cmd += ["-k",a.test_filter]
raise SystemExit(subprocess.call(cmd,env=os.environ))
