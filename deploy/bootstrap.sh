#!/bin/sh
# VM metadata may contain this script, never credentials.
set -eu
umask 077
if [ -f /var/lib/kiomega-bootstrap.done ]; then
    exit 0
fi
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y docker.io docker-compose-v2 python3 ca-certificates
install -d -m 0700 /opt/kiomega-bot /opt/kiomega-bot/.local
systemctl enable --now docker
touch /var/lib/kiomega-bootstrap.done
