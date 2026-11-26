#!/usr/bin/env bash
# Run as the Ubuntu SSH user with Docker access. Keep credentials on the server.
set -euo pipefail
umask 077

name=movie-ticket-ntfy
state="$HOME/.local/share/$name"
image=binwiederhier/ntfy@sha256:038da2be5e668fee6d36a62884eea48975e1b71c29a56964e5298c1b9165a573
port=8786
https_port=8443
topic=movie-ticket-alerts
hostname=$(tailscale status --json | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))')
[[ $hostname =~ ^[a-z0-9.-]+\.ts\.net$ ]] || { echo 'Tailscale DNS name unavailable.' >&2; exit 1; }
base="https://$hostname:$https_port"
endpoint="$base/$topic"

bootstrap() {
    if [[ ! -d $state ]]; then
        if docker container inspect "$name" >/dev/null 2>&1 || [[ -n $(ss -H -ltn "sport = :$port") ]]; then
            echo 'The ntfy container name or loopback port is already in use.' >&2
            return 1
        fi
        mkdir -p -- "$(dirname -- "$state")"
        local scratch
        scratch=$(mktemp -d "${state}.XXXXXXXX")
        (
            trap 'test -z "$scratch" || rm -rf -- "$scratch"' EXIT
            docker pull "$image" >/dev/null
            openssl rand -hex 20 > "$scratch/phone-password"
            python3 -c 'import secrets,string; print("tk_" + "".join(secrets.choice(string.ascii_lowercase + string.digits) for _ in range(29)))' > "$scratch/publisher-token"
            local phone_hash publisher_hash
            phone_hash=$({ cat "$scratch/phone-password"; cat "$scratch/phone-password"; } |
                docker run --rm -i "$image" user hash)
            publisher_hash=$(password=$(openssl rand -hex 20); printf '%s\n%s\n' "$password" "$password" |
                docker run --rm -i "$image" user hash)
            [[ ${#phone_hash} == 60 && ${#publisher_hash} == 60 ]]
            cat > "$scratch/server.yml" <<CONFIG
base-url: "$base"
listen-http: ":8080"
behind-proxy: true
auth-file: "/var/cache/ntfy/auth.db"
auth-default-access: "deny-all"
cache-file: "/var/cache/ntfy/cache.db"
auth-users:
  - "movie-publisher:$publisher_hash:user"
  - "movie-phone:$phone_hash:user"
auth-access:
  - "movie-publisher:$topic:wo"
  - "movie-phone:$topic:ro"
auth-tokens:
  - "movie-publisher:$(cat "$scratch/publisher-token"):Movie ticket monitor"
CONFIG
            mkdir "$scratch/cache"
            mv -nT -- "$scratch" "$state"
        )
    fi
    [[ ! -L $state && -O $state && $(stat -c %a "$state") == 700 ]]
    if ! docker container inspect "$name" >/dev/null 2>&1; then
        docker run -d --name "$name" --restart unless-stopped --user "$(id -u):$(id -g)" \
            --cap-drop ALL --security-opt no-new-privileges --pids-limit 128 \
            -p "127.0.0.1:$port:8080" \
            -v "$state/server.yml:/etc/ntfy/server.yml:ro" -v "$state/cache:/var/cache/ntfy" \
            "$image" serve >/dev/null
    elif [[ $(docker inspect --format '{{.State.Running}}' "$name") != true ]]; then
        docker start "$name" >/dev/null
    fi
    for _ in {1..20}; do
        if curl --noproxy '*' -fsS --max-time 1 "http://127.0.0.1:$port/v1/health" >/dev/null; then
            break
        fi
        sleep 0.5
    done
    curl --noproxy '*' -fsS --max-time 3 "http://127.0.0.1:$port/v1/health" >/dev/null
    echo "Private ntfy is ready on 127.0.0.1:$port."
}

check_permissions() {
    python3 - "$state" "$1/$topic" <<'PY'
import base64
import pathlib
import sys
import urllib.error
import urllib.request

state, endpoint = pathlib.Path(sys.argv[1]), sys.argv[2]
token = (state / "publisher-token").read_text().strip()
password = (state / "phone-password").read_text().strip()
phone = "Basic " + base64.b64encode(f"movie-phone:{password}".encode()).decode()

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
def status(url, *, auth=None, body=None, title=None):
    headers = {"Authorization": auth} if auth else {}
    if title:
        headers["Title"] = title
    request = urllib.request.Request(url, headers=headers, data=body)
    try:
        with opener.open(request, timeout=10) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code

poll = endpoint + "/json?poll=1"
deny = {401, 403}
if not (
    status(poll) in deny and status(endpoint, body=b"ACL probe") in deny
    and status(poll, auth="Bearer " + token) in deny
    and status(endpoint, auth=phone, body=b"ACL probe") in deny
    and status(poll, auth=phone) == 200
):
    raise SystemExit("ntfy permission check failed; monitor settings were not changed.")
print("Confirmed: anonymous access denied, phone read-only, and publisher cannot read.")
if endpoint.startswith("http://127.0.0.1:"):
    if status(
        endpoint, auth="Bearer " + token,
        body=b"The private ntfy server accepted a local setup check. No tickets were queried.",
        title="Movie monitor setup check",
    ) != 200:
        raise SystemExit("ntfy rejected the publisher test.")
    print("Confirmed: the publisher token can write to this topic.")
PY
}

connect() {
    [[ -r $state/publisher-token ]] || { echo 'Run --bootstrap first.' >&2; return 1; }
    local existing
    existing=$(tailscale serve status --json | python3 -c '
import json, sys
config = json.load(sys.stdin)
handler = (config.get("Web") or {}).get(sys.argv[1], {}).get("Handlers", {}).get("/", {})
print(handler.get("Proxy", ""))
' "$hostname:$https_port")
    if [[ -z $existing ]]; then
        if [[ -n $(ss -H -ltn "sport = :$https_port") ]]; then
            echo 'The requested HTTPS port is already in use.' >&2
            return 1
        fi
        sudo tailscale serve --bg --https="$https_port" "http://127.0.0.1:$port"
    elif [[ $existing != "http://127.0.0.1:$port" ]]; then
        echo 'An unrelated service already uses this Tailscale route.' >&2
        return 1
    fi
    check_permissions "$base"

    local settings=/etc/movie-ticket-monitor/.env
    sudo python3 -c '
import os, re, stat, sys, tempfile
from pathlib import Path

path = Path(sys.argv[1])
url = sys.argv[2]
token = sys.stdin.read().strip()
if not re.fullmatch(r"tk_[a-z0-9]{29}", token):
    raise SystemExit("The stored ntfy publisher token is invalid.")
info = path.lstat()
if not stat.S_ISREG(info.st_mode) or info.st_uid != 0:
    raise SystemExit("Expected the existing root-owned monitor configuration.")
contents = path.read_text()
previous = re.findall(r"^NTFY_TOPIC_URL=(.*)$", contents, re.M)
if previous not in (["https://example.invalid/movie-monitor"], [url]):
    raise SystemExit("An unrelated ntfy topic is already configured; it was not changed.")
body = "\n".join(line for line in contents.splitlines() if not re.match(r"^\s*(?:export\s+)?NTFY_(?:TOPIC_URL|ACCESS_TOKEN)\s*=", line))
descriptor, tmp = tempfile.mkstemp(dir=path.parent, prefix=".env.ntfy.")
try:
    with os.fdopen(descriptor, "w") as file:
        os.fchown(file.fileno(), info.st_uid, info.st_gid)
        os.fchmod(file.fileno(), 0o640)
        file.write(f"{body}\n\nNTFY_TOPIC_URL={url}\nNTFY_ACCESS_TOKEN={token}\n")
        file.flush()
        os.fsync(file.fileno())
    os.replace(tmp, path)
finally:
    Path(tmp).unlink(missing_ok=True)
' "$settings" "$endpoint" < "$state/publisher-token"

    echo "Subscribe to $endpoint as movie-phone."
    echo "Read your phone password in your private SSH terminal: cat \"$state/phone-password\""
    echo 'Sending one labeled HTTPS test from the installed monitor.'
    sudo -u movie-ticket /opt/movie-ticket-monitor/current/.venv/bin/python \
        /opt/movie-ticket-monitor/current/main.py --env-file "$settings" --test-alert
}

case "${1:-}" in
    --bootstrap) bootstrap; check_permissions "http://127.0.0.1:$port" ;;
    --connect) connect ;;
    *) echo 'Usage: setup_private_ntfy.sh --bootstrap | --connect' >&2; exit 2 ;;
esac
