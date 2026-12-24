#!/bin/sh
# Makes this server one of several PAMX servers behind a load balancer: writes its part of .env
# and, on the first server, the keys they share in ha-keys/. See docs/HIGH_AVAILABILITY.md.
# Run as root; again after a change, with all options.
#
#   sudo sh deploy/ha/prepare.sh --name pamx-1 --address 10.0.0.11 --others 10.0.0.12 \
#     --db 10.0.0.31,10.0.0.32 --balancers 10.0.0.21,10.0.0.22 --s3 https://s3.example.com
set -eu
cd "$(dirname "$0")/../.."
name= address= others= db= balancers= s3=
usage() { sed -n '2,8s/^# \{0,1\}//p' "$0" >&2; exit 2; }
while [ $# -gt 0 ]; do
  [ $# -ge 2 ] || usage
  case "$1" in
    --name) name=$2 ;;
    --address) address=$2 ;;
    --others) others=$2 ;;
    --db) db=$2 ;;
    --balancers) balancers=$2 ;;
    --s3) s3=$2 ;;
    *) usage ;;
  esac
  shift 2
done
for given in "$name" "$address" "$others" "$db" "$balancers" "$s3"; do
  [ -n "$given" ] || usage
  case "$given" in *[!A-Za-z0-9.,:/_-]*) echo "Not allowed in an option: $given" >&2; exit 2 ;; esac
done
[ "$(id -u)" = 0 ] || { echo "Run with sudo" >&2; exit 1; }
[ -f .env ] || { echo "No .env here: run scripts/docker-init-env.sh, or copy it from the first server" >&2; exit 1; }

value() { sed -n "s/^$1=//p" .env | tail -n 1; }
put() { # name, value: replaces the line, or adds it
  written=$(mktemp .env.new.XXXXXX)
  chmod 600 "$written"
  grep -v "^$1=" .env > "$written" || true
  printf '%s=%s\n' "$1" "$2" >> "$written"
  cat "$written" > .env  # keeps the owner
  rm -f "$written"
}
json() { # a,b -> "a","b"
  printf '"%s"' "$(printf %s "$1" | sed 's/,/","/g')"
}

hosts= ports= url=
for one in $(printf %s "$db" | tr , ' '); do
  host=${one%%:*} port=5432
  [ "$host" = "$one" ] || port=${one#*:}
  hosts=${hosts:+$hosts,}$host
  ports=${ports:+$ports,}$port
  url="${url:+$url&}host=$host:$port"
done
put COMPOSE_FILE docker-compose.yml:docker-compose.ha.yml
put WARDX_NODE_NAME "$name"
put WARDX_NODE_ADDRESS "$address"
put WARDX_OTHER_GATEWAYS "$others"
put WARDX_DB_HOSTS "$hosts"
put WARDX_DB_PORTS "$ports"
put WARDX_DB_URL_HOSTS "'$url'"
put WARDX_LOAD_BALANCERS "[$(json "$balancers")]"
put WARDX_TRUSTED_PROXIES "[\"172.16.0.0/12\",$(json "$balancers")]"
case "$s3" in http://*) put WARDX_S3_SECURE false ;; *) put WARDX_S3_SECURE true ;; esac
s3=${s3#http://} s3=${s3#https://}
put WARDX_S3_ENDPOINT "${s3%/}"
[ -n "$(value WARDX_HA_EXPECT_SYNC_STANDBY)" ] || put WARDX_HA_EXPECT_SYNC_STANDBY true
[ -n "$(value WARDX_S3_BUCKET)" ] || put WARDX_S3_BUCKET pamx-recordings

mkdir -p ha-keys
if [ ! -s ha-keys/gateway_host_key ]; then
  # A server that was single before keeps the key people's SSH clients already know.
  old=$(docker volume inspect -f '{{.Mountpoint}}' wardx_wardx-data 2>/dev/null || true)
  if [ -n "$old" ] && [ -s "$old/keys/gateway_host_key" ]; then
    cp "$old/keys/gateway_host_key" ha-keys/gateway_host_key
  else
    ssh-keygen -q -t ed25519 -N '' -C pamx-gateway -f ha-keys/gateway_host_key
    rm -f ha-keys/gateway_host_key.pub
  fi
  echo "Made ha-keys/: copy it and .env to the other servers before you run this there."
fi
if [ ! -s ha-keys/rdp_tls.pem ]; then
  public=$(value WARDX_GATEWAY_PUBLIC_HOST)
  openssl req -x509 -newkey rsa:2048 -nodes -days 1825 -subj "/CN=${public:-pamx}" \
    -keyout ha-keys/key.tmp -out ha-keys/cert.tmp 2> /dev/null \
    || { echo "openssl could not make a certificate" >&2; exit 1; }
  cat ha-keys/key.tmp ha-keys/cert.tmp > ha-keys/rdp_tls.pem
  rm -f ha-keys/key.tmp ha-keys/cert.tmp
fi
# The user the gateway runs as.
chown -R 10001:10001 ha-keys
chmod 700 ha-keys
chmod 600 ha-keys/*

for needed in WARDX_S3_ACCESS_KEY WARDX_S3_SECRET_KEY; do
  [ -n "$(value $needed)" ] || echo "Still to do: set $needed in .env"
done
echo "This server is $name. Next: docker compose up -d --build"
