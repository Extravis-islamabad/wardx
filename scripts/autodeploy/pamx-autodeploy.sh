#!/bin/bash
# Deploys the newest PAMX version whose tests passed on GitHub. Run by pamx-autodeploy.timer
# as root; see docs/AUTODEPLOY.md. Touches only the PAMX compose project and its images.
set -euo pipefail

APP=${PAMX_APP:-/home/PAM/wardx}
BACKUPS=${PAMX_BACKUPS:-/home/PAM/backups}
STATE=${PAMX_STATE:-/var/lib/pamx-autodeploy}
REMOTE=${PAMX_REMOTE:-https://github.com/Extravis-islamabad/wardx.git}
REF=refs/deploy/ready
MIN_FREE_GB=${PAMX_MIN_FREE_GB:-8}
KEEP=5
export GIT_TERMINAL_PROMPT=0

mkdir -p "$STATE"
exec 9>"$STATE/lock"
flock -n 9 || exit 0  # the previous deployment is still running
cd "$APP"

NEW=$(git ls-remote "$REMOTE" "$REF" | cut -f1)
OLD=$(git rev-parse HEAD)
[ -n "$NEW" ] || exit 0
[ "$NEW" != "$OLD" ] || exit 0
[ "$NEW" != "$(cat "$STATE/failed" 2>/dev/null || true)" ] || exit 0  # needs a newer push

say() { echo "$*"; echo "$(date -u +%FT%TZ) $*" >> "$STATE/history"; }
# Remember the version so it is not tried again every minute; a newer push is.
give_up() { echo "$NEW" > "$STATE/failed"; say "FAILED ${NEW:0:7}: $*"; exit 1; }

# One of several servers may wait, so that they do not all restart at once
# (docs/HIGH_AVAILABILITY.md).
DELAY=${PAMX_DELAY_MINUTES:-0}
if [ "$DELAY" -gt 0 ]; then
  [ "$(cat "$STATE/waiting" 2>/dev/null || true)" = "$NEW" ] || echo "$NEW" > "$STATE/waiting"
  [ $(( $(date +%s) - $(stat -c %Y "$STATE/waiting") )) -ge $((DELAY * 60)) ] || exit 0
fi

git fetch -q "$REMOTE" "$REF"
if git merge-base --is-ancestor "$NEW" "$OLD"; then exit 0; fi  # already have something newer
git merge-base --is-ancestor "$OLD" "$NEW" || give_up "this server has commits GitHub lacks"
[ -z "$(git status --porcelain --untracked-files=no)" ] || give_up "files were edited on this server"
FREE=$(df -Pk "$APP" | awk 'NR==2 {print int($4 / 1048576)}')
[ "$FREE" -ge "$MIN_FREE_GB" ] || give_up "only ${FREE} GB of disk space is free"
say "deploying ${NEW:0:7} over ${OLD:0:7}"

STAMP=$(date -u +%Y%m%d-%H%M%S)
# Every company has its own database, so all of them are backed up. A failed backup stops
# the deployment.
install -d -m 700 "$BACKUPS" "$BACKUPS/auto-$STAMP" || give_up "no backup folder could be made"
sql_list='psql -At -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT datname FROM pg_database WHERE NOT datistemplate"'
DATABASES=$(docker compose exec -T db sh -c "$sql_list" < /dev/null) || give_up "could not list the databases"
[ -n "$DATABASES" ] || give_up "could not list the databases"
umask 077
for name in $DATABASES; do
  file="$BACKUPS/auto-$STAMP/$name.dump"
  docker compose exec -T db sh -c 'pg_dump -Fc -U "$POSTGRES_USER" "$1"' sh "$name" < /dev/null > "$file" \
    && docker compose exec -T db pg_restore -l < "$file" > /dev/null \
    || give_up "the backup of database $name failed"
done
umask 022

for image in wardx-backend wardx-frontend; do
  docker tag "$image:latest" "$image:before-auto-$STAMP" || give_up "no current $image image to go back to"
done

put_back() {
  git reset -q --keep "$OLD"
  for image in wardx-backend wardx-frontend; do
    docker tag "$image:before-auto-$STAMP" "$image:latest"
  done
}

git merge -q --ff-only "$NEW" || give_up "the new code could not be checked out"
if ! docker compose build; then
  put_back
  give_up "the build failed; the running version was not touched"
fi
if ! docker compose up -d --wait --wait-timeout 240; then
  docker compose logs --tail 60 api gateway web || true
  put_back
  # Databases are never restored by themselves: that could lose newer passwords.
  if docker compose up -d --no-build --wait --wait-timeout 240; then
    give_up "the new version did not start; ${OLD:0:7} is running again (backup: auto-$STAMP)"
  fi
  give_up "neither the new version nor ${OLD:0:7} starts; PAMX IS DOWN (backup: auto-$STAMP)"
fi
rm -f "$STATE/failed"
say "OK ${NEW:0:7} is running (backup: auto-$STAMP)"

# Keep the last few of what this script itself made; nothing else is ever removed.
ls -1d "$BACKUPS"/auto-*/ 2>/dev/null | sort | head -n -"$KEEP" | while read -r old; do rm -rf -- "$old"; done
for image in wardx-backend wardx-frontend; do
  docker image ls "$image" --format '{{.Tag}}' | grep '^before-auto-' | sort | head -n -"$KEEP" \
    | while read -r tag; do docker image rm "$image:$tag" > /dev/null || true; done
done
