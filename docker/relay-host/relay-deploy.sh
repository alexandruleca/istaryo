#!/bin/sh
# The only thing the GitHub deploy key of alexandruleca/istaryo (repository secret
# RELAY_DEPLOY_SSH_KEY) may run on this node: its forced command in
# /root/.ssh/authorized_keys. It takes one of two requests. "status" prints how the
# instances' peer certificates stand (relay-renew.py status, ADR 0544) and changes
# nothing. "deploy v<major>.<minor>.<patch>" moves the public relay's instances (stack
# imprint: relay-a, relay-b, relay-c) to that image one at a time. Each one stops,
# starts on the new version and must see the other two over mutual TLS before the
# next one stops, so two always serve. Swarm rolls
# a service back when its new task fails to start; the script then stops there.
# When all three run it, it writes the tag into imprint-relay.yml, so a later
# `docker stack deploy` keeps it. Any other request is refused. Output goes back to the
# workflow's log. The copy in the repository (docker/relay-host/) mirrors this file.
set -eu
refuse() { echo "refused: only 'deploy v<major>.<minor>.<patch>' or 'status' is allowed" >&2; exit 2; }
request=${SSH_ORIGINAL_COMMAND:-}
case "$request" in
  status) exec /usr/bin/python3 -I /root/stacks/relay-renew.py status ;;
  "deploy v"*) version=${request#deploy } ;;
  *) refuse ;;
esac
case "$version" in *[!0-9v.]*) refuse ;; esac
printf '%s\n' "$version" | grep -Eqx 'v[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}' || refuse

stack_file=/root/stacks/imprint-relay.yml
image=ghcr.io/alexandruleca/imprint-relay:$version
services="imprint_relay-a imprint_relay-b imprint_relay-c"

# One deploy at a time: a second waits for the first.
exec 9>/run/relay-deploy.lock
flock -w 900 9 || { echo "another relay deploy still runs" >&2; exit 3; }

health() { # service: the /health of its running task, from inside it
  c=$(docker ps -q --filter "label=com.docker.swarm.service.name=$1" --filter status=running | head -1)
  [ -n "$c" ] && docker exec "$c" wget -qO- -T 3 http://127.0.0.1:8430/health 2>/dev/null
}
ready() { # service [version]: it answers ok, sees the other two and runs that version
  health "$1" | python3 -I -c '
import json, sys
h = json.load(sys.stdin)
want = sys.argv[1] if len(sys.argv) > 1 else h.get("version")
sys.exit(0 if h.get("status") == "ok" and h.get("peers") == 2 and h.get("version") == want else 1)
' ${2:+"$2"}
}
wait_ready() { # service [version]: up to two minutes
  for _ in $(seq 60); do ready "$@" && return 0; sleep 2; done
  return 1
}
describe() { health "$1" | python3 -I -c '
import json, sys
h = json.load(sys.stdin)
print("version", h.get("version"), "peers", h.get("peers"), h.get("status"))' 2>/dev/null || echo "no answer"; }

for s in $services; do
  docker service inspect "$s" >/dev/null 2>&1 || { echo "$s is not deployed; deploy $stack_file first" >&2; exit 1; }
  wait_ready "$s" || { echo "$s is not whole before the deploy: $(describe "$s")" >&2; exit 1; }
done

for s in $services; do
  current=$(docker service inspect "$s" --format '{{.Spec.TaskTemplate.ContainerSpec.Image}}')
  if [ "${current%@*}" = "$image" ] && ready "$s" "$version"; then
    echo "$s: already runs $version"
    continue
  fi
  echo "$s: updating to $version"
  if ! docker service update --quiet --detach=false --with-registry-auth --image "$image" "$s"; then
    echo "$s: the update failed or was rolled back" >&2
    exit 1
  fi
  # Swarm reports success after a rollback too; check what runs.
  running=$(docker service inspect "$s" --format '{{.Spec.TaskTemplate.ContainerSpec.Image}}')
  case "$running" in
    "$image"@*|"$image") ;;
    *) echo "$s: rolled back, runs ${running%@*}" >&2; exit 1 ;;
  esac
  if ! wait_ready "$s" "$version"; then
    echo "$s: does not join the other two on $version: $(describe "$s")" >&2
    exit 1
  fi
  echo "$s: runs $version and sees the other two"
done

sed -i "s#ghcr.io/alexandruleca/imprint-relay:v[0-9.]*#$image#" "$stack_file"
echo "All three instances run $version; $stack_file names it"
