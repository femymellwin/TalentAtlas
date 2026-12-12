#!/usr/bin/env bash
# Run as ubuntu on the existing VM, after the scoped MySQL grant is in place.
set -euo pipefail
cd /mnt/data/talentatlas/app
/mnt/data/talentatlas/venv/bin/python scripts/legacy_bridge.py migrate
# Abort before touching Apache if the runtime database account cannot connect.
set -a
source /mnt/data/talentatlas/.env
set +a
/mnt/data/talentatlas/venv/bin/python -c 'from app.db import engine; from sqlalchemy import text; c=engine.connect(); c.execute(text("SELECT 1")); c.close()'
if ! id talentatlas >/dev/null 2>&1; then
 sudo useradd --system --home-dir /mnt/data/talentatlas --shell /usr/sbin/nologin talentatlas
fi
sudo chgrp talentatlas /mnt/data/talentatlas
sudo chgrp -R talentatlas /mnt/data/talentatlas/app
sudo chmod -R g+rX /mnt/data/talentatlas/app
sudo install -m 644 deploy/talentatlas.service deploy/talentatlas-worker.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now talentatlas.service talentatlas-worker.service
# The Host header must match ALLOWED_HOSTS; the backend only listens on loopback.
for attempt in $(seq 1 20); do
 if curl --fail --silent -H 'Host: leadoerp.com' http://127.0.0.1:8010/readyz >/dev/null; then break; fi
 if [ "$attempt" = 20 ]; then echo 'Backend is not ready; Apache has not been changed.'; exit 1; fi
 sleep 1
done
sudo a2enmod proxy proxy_http headers
sudo install -m 644 deploy/talentatlas-location.conf /etc/apache2/talentatlas-location.conf
sudo python3 - <<'PY'
from pathlib import Path
import shutil
p=Path('/etc/apache2/sites-available/000-default-le-ssl.conf')
s=p.read_text(); marker='Include /etc/apache2/talentatlas-location.conf'
if marker not in s:
 shutil.copy2(p,'/mnt/data/talentatlas/apache-ssl-before-talentatlas.conf')
 p.write_text(s.replace('</VirtualHost>',marker+'\n</VirtualHost>'))
PY
if ! sudo apache2ctl configtest; then
 sudo cp /mnt/data/talentatlas/apache-ssl-before-talentatlas.conf /etc/apache2/sites-available/000-default-le-ssl.conf
 echo 'Apache configuration restored; no reload performed.'; exit 1
fi
sudo systemctl reload apache2
curl --fail --silent --resolve leadoerp.com:443:127.0.0.1 https://leadoerp.com/talentatlas/readyz
printf '\nTalentAtlas route: https://leadoerp.com/talentatlas/\n'
