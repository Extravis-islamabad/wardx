#!/bin/bash
# Two PAMX servers, their database, store and load balancer on one machine, set up as
# docs/HIGH_AVAILABILITY.md says. For GitHub's throwaway machines only: it adds addresses to the
# machine and writes .env. check.py then uses and breaks it.
set -euo pipefail
cd "$(dirname "$0")/../../.."
REPO=$PWD
[ "${CI:-}" = true ] || { echo "Only for a throwaway machine (CI=true)" >&2; exit 1; }
SECOND=$REPO/../second

sudo ip link add pamx type dummy
sudo ip link set pamx up
for address in 1 11 12 77; do sudo ip addr add "10.99.0.$address/24" dev pamx; done

sh scripts/docker-init-env.sh > /dev/null
{
  echo 'WARDX_MFA_REQUIRED_ROLES=[]'
  echo 'WARDX_GATEWAY_PUBLIC_HOST=10.99.0.1'
  echo 'WARDX_S3_ACCESS_KEY=pamx'
  echo "WARDX_S3_SECRET_KEY=$(openssl rand -hex 16)"
  echo 'WARDX_HA_EXPECT_SYNC_STANDBY=false'
} >> .env
value() { sed -n "s/^$1=//p" .env | tail -n 1; }

docker run -d --name shared-db -p 10.99.0.1:5432:5432 -e POSTGRES_USER=wardx -e POSTGRES_DB=wardx \
  -e POSTGRES_PASSWORD="$(value POSTGRES_PASSWORD)" postgres:17-alpine > /dev/null
docker run -d --name shared-store -p 10.99.0.1:9000:9000 -e MINIO_ROOT_USER=pamx \
  -e MINIO_ROOT_PASSWORD="$(value WARDX_S3_SECRET_KEY)" \
  pgsty/minio:RELEASE.2026-08-04T00-00-00Z server /data > /dev/null
docker build -q -t wardx-lab/linux-ssh:1 lab/linux > /dev/null
docker run -d --name target -p 10.99.0.1:2242:22 \
  -e LAB_USERS="wardx_rot_sess:$(value WARDX_S3_SECRET_KEY)" wardx-lab/linux-ssh:1 > /dev/null

# The load balancer comes from 10.99.0.1, being on this machine. The database's first address does
# not answer: a standby that is down must not matter.
prepare() { # directory, name, address, other
  sudo sh "$1/deploy/ha/prepare.sh" --name "$2" --address "$3" --others "$4" \
    --db 10.99.0.1:5999,10.99.0.1:5432 --balancers 10.99.0.1 --s3 http://10.99.0.1:9000
}
ports() { # directory, console, ssh, rdp: they share one machine here
  sed -i "s/^WARDX_WEB_PORT=.*/WARDX_WEB_PORT=$2/; s/^WARDX_GATEWAY_PORT=.*/WARDX_GATEWAY_PORT=$3/; s/^WARDX_RDP_PORT=.*/WARDX_RDP_PORT=$4/" "$1/.env"
}
ports . 3741 12222 13390
prepare . pamx-1 10.99.0.11 10.99.0.12
sudo cp -a "$REPO" "$SECOND"  # with .env and ha-keys, as the guide says
sudo chown "$(id -u):$(id -g)" "$SECOND"
ports "$SECOND" 3742 22222 23390
prepare "$SECOND" pamx-2 10.99.0.12 10.99.0.11

docker compose -p first build -q
docker compose -p first up -d --wait --wait-timeout 240
(cd "$SECOND" && docker compose -p second up -d --no-build --wait --wait-timeout 240)

openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj /CN=10.99.0.1 \
  -addext subjectAltName=IP:10.99.0.1 -keyout lb.key -out lb.crt 2> /dev/null
cat lb.key lb.crt > lb.pem
sed -e 's/10\.0\.0\.11:2222/10.99.0.11:12222/; s/10\.0\.0\.12:2222/10.99.0.12:22222/' \
  -e 's/10\.0\.0\.11:3390/10.99.0.11:13390/; s/10\.0\.0\.12:3390/10.99.0.12:23390/' \
  -e 's/10\.0\.0\.11:3741 check port 2222/10.99.0.11:3741 check port 12222/' \
  -e 's/10\.0\.0\.12:3741 check port 2222/10.99.0.12:3742 check port 22222/' \
  -e 's/10\.0\.0\.11/10.99.0.11/; s/10\.0\.0\.12:3741/10.99.0.12:3742/' \
  -e 's/bind :/bind 10.99.0.1:/' deploy/ha/haproxy.cfg > lb.cfg
# GitHub's machine sometimes has something of its own on 443; only its own address is ours.
sudo ss -ltnp '( sport = :443 or sport = :80 )'
docker run -d --name balancer --network host --user root \
  -v "$PWD/lb.cfg:/usr/local/etc/haproxy/haproxy.cfg:ro" -v "$PWD/lb.pem:/etc/haproxy/pamx.pem:ro" \
  haproxy:3.2-alpine > /dev/null
timeout 60 bash -c 'until curl -sf --cacert lb.crt https://10.99.0.1/api/v1/health/ready > /dev/null; do sleep 1; done' \
  || { docker logs balancer; exit 1; }
