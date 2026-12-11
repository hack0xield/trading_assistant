#!/usr/bin/env bash
# deploy/bootstrap.sh <target>: hardens the target's host; safe to run again (ARCH-6.8,
# B0-deploy-skeleton D-7, AC-34..AC-38).
#
# On the admin's machine it checks that the SSH user has a key, copies itself to the host and runs
# `sudo bash /tmp/bt-bootstrap.sh --remote <user>` there. The remote part is this file alone: it
# never sources deploy/lib.sh. Each remote item checks first, changes only what differs and
# prints `ok <item>` or `changed <item>`. Works on Ubuntu LTS and Ubuntu 26.04.
set -euo pipefail

REMOTE_PATH=/tmp/bt-bootstrap.sh
KEY_LINE='^(ssh-|ecdsa-|sk-)'
USER_NAME='^[a-z_][a-z0-9_.-]*$'

# ---------------------------------------------------------------------------------------------
# The admin's machine.

local_main() {
    # shellcheck source=deploy/lib.sh
    source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
    load_target "${1:-}"
    [[ -n $SSH_TARGET ]] || die "bootstrap.sh needs SSH_TARGET in deploy/targets/$TARGET.env"

    local out user="" keys=""
    # shellcheck disable=SC2016 # expanded on the host
    out=$(ssh "$SSH_TARGET" 'echo "user=$(id -un)"; echo "keys=$(grep -cE "'"$KEY_LINE"'" ~/.ssh/authorized_keys 2>/dev/null || true)"') ||
        die "cannot reach $SSH_TARGET over SSH"
    while IFS= read -r line; do
        case $line in
        user=*) user=${line#user=} ;;
        keys=*) keys=${line#keys=} ;;
        esac
    done <<<"$out"
    [[ $user =~ $USER_NAME ]] || die "unexpected user name from $SSH_TARGET"
    [[ ${keys:-0} =~ ^[0-9]+$ && ${keys:-0} -gt 0 ]] ||
        die "no SSH key for $user; refusing to turn off password login"
    echo "SSH key found for $user on $SSH_TARGET"

    run scp -q "$BT_ROOT/deploy/bootstrap.sh" "$SSH_TARGET:$REMOTE_PATH"
    run ssh -t "$SSH_TARGET" sudo bash "$REMOTE_PATH" --remote "$user"
}

# ---------------------------------------------------------------------------------------------
# The host, as root.

CHANGED=0

ok() { echo "ok $*"; }
changed() {
    echo "changed $*"
    CHANGED=$((CHANGED + 1))
}
fail() {
    echo "bootstrap: $*" >&2
    exit 1
}

apt_install() {
    DEBIAN_FRONTEND=noninteractive apt-get install -y -q "$@" >/dev/null
}

# write_if_different <path> <mode> <content>: returns 0 when the file was written.
write_if_different() {
    local path=$1 mode=$2 content=$3
    if [[ -f $path ]] && [[ "$(cat "$path")" == "$content" ]]; then
        return 1
    fi
    install -d -m 0755 "$(dirname "$path")"
    printf '%s\n' "$content" >"$path.tmp"
    chmod "$mode" "$path.tmp"
    mv "$path.tmp" "$path"
}

docker_engine() {
    if command -v docker >/dev/null && docker compose version >/dev/null 2>&1; then
        ok docker
        return
    fi
    if ! command -v docker >/dev/null; then
        # Docker's apt repository (https://docs.docker.com/engine/install/ubuntu/).
        apt-get update -q >/dev/null
        apt_install ca-certificates curl
        install -m 0755 -d /etc/apt/keyrings
        curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
        chmod a+r /etc/apt/keyrings/docker.asc
        local codename
        codename=$(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}")
        printf '%s\n' "Types: deb" "URIs: https://download.docker.com/linux/ubuntu" \
            "Suites: $codename" "Components: stable" "Signed-By: /etc/apt/keyrings/docker.asc" \
            >/etc/apt/sources.list.d/docker.sources
        apt-get update -q >/dev/null
        apt_install docker-ce docker-ce-cli containerd.io docker-buildx-plugin \
            docker-compose-plugin
    else
        apt-get update -q >/dev/null
        if apt-cache show docker-compose-plugin >/dev/null 2>&1; then
            apt_install docker-compose-plugin
        else
            apt_install docker-compose-v2
        fi
    fi
    docker compose version >/dev/null || fail "docker compose is still missing"
    changed docker
}

docker_boot() {
    if systemctl is-enabled --quiet docker && systemctl is-active --quiet docker; then
        ok docker-at-boot
    else
        systemctl enable --now docker
        changed docker-at-boot
    fi
}

docker_group() {
    local user=$1
    if id -nG "$user" | tr ' ' '\n' | grep -qx docker; then
        ok "docker-group $user"
    else
        usermod -aG docker "$user"
        changed "docker-group $user (takes effect at its next login)"
    fi
}

daemon_json() {
    local path=/etc/docker/daemon.json
    local want
    want=$(
        cat <<'EOF'
{
  "live-restore": true,
  "log-driver": "local",
  "log-opts": {
    "max-size": "20m",
    "max-file": "5"
  }
}
EOF
    )
    if [[ -f $path ]] && python3 -c 'import json, sys
sys.exit(json.load(open(sys.argv[1])) != json.loads(sys.argv[2]))' "$path" "$want" 2>/dev/null; then
        ok daemon.json
        return
    fi
    if [[ -f $path ]]; then
        local backup
        backup="$path.bak-$(date -u +%Y%m%d%H%M%S)"
        cp -p "$path" "$backup"
        echo "saved the old $path as $backup"
    fi
    install -d -m 0755 /etc/docker
    printf '%s\n' "$want" >"$path.new"
    if dockerd --help 2>/dev/null | grep -q -- '--validate'; then
        dockerd --validate --config-file="$path.new" >/dev/null || fail "dockerd rejects $path.new"
    fi
    chmod 0644 "$path.new"
    mv "$path.new" "$path"
    # Containers created before this keep their old log settings; with live-restore off before
    # this restart, running containers stop and `restart: unless-stopped` brings them back.
    systemctl restart docker
    changed daemon.json
}

sshd_hardening() {
    local path=/etc/ssh/sshd_config.d/00-hardening.conf
    # 00- sorts before cloud-init's 50-cloud-init.conf, and sshd keeps the first value it reads.
    local want
    want=$(
        cat <<'EOF'
# Written by backtester/deploy/bootstrap.sh (B0-deploy-skeleton AC-34).
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
EOF
    )
    grep -qE '^[[:space:]]*Include[[:space:]]+/etc/ssh/sshd_config\.d/\*\.conf' /etc/ssh/sshd_config ||
        fail "/etc/ssh/sshd_config does not include sshd_config.d/*.conf; fix it by hand"
    install -d -m 0755 /run/sshd # sshd -t needs it while socket activation keeps sshd stopped
    local old=""
    [[ -f $path ]] && old=$(cat "$path")
    if write_if_different "$path" 0644 "$want"; then
        if ! sshd -t; then
            if [[ -n $old ]]; then printf '%s\n' "$old" >"$path"; else rm -f "$path"; fi
            fail "sshd -t rejects the new config; $path restored"
        fi
        if systemctl is-active --quiet ssh; then systemctl reload ssh; fi
        changed sshd
    else
        ok sshd
    fi
    local effective setting
    effective=$(sshd -T)
    for setting in "passwordauthentication no" "kbdinteractiveauthentication no" \
        "permitrootlogin no"; do
        grep -qx "$setting" <<<"$effective" || fail "sshd -T does not show '$setting'"
    done
}

ufw_firewall() {
    local ports
    ports=$(sshd -T | awk '$1 == "port" {print $2}' | sort -u | tr '\n' ' ')
    [[ $ports == "22 " ]] || fail "sshd listens on port(s) ${ports% }, not 22; ufw would lock you out"
    command -v ufw >/dev/null || {
        apt-get update -q >/dev/null
        apt_install ufw
    }

    if grep -qx 'DEFAULT_INPUT_POLICY="DROP"' /etc/default/ufw; then
        ok ufw-deny-incoming
    else
        ufw default deny incoming >/dev/null
        changed ufw-deny-incoming
    fi

    local rules
    # `ufw show added` lists each rule as the command that added it, even while ufw is off.
    rules=$(ufw show added | sed -n 's/^ufw //p')
    # 80 and 443 serve the public read-only proxy (B2-run-viewer AC-49).
    local port
    for port in 22 80 443; do
        if sed 's/ comment .*//' <<<"$rules" | grep -qx "allow $port/tcp"; then
            ok "ufw-allow-$port/tcp"
        else
            ufw allow "$port/tcp" >/dev/null
            changed "ufw-allow-$port/tcp"
        fi
    done
    local rule words
    while IFS= read -r rule; do
        rule=${rule%% comment *}
        [[ -z $rule || $rule == "allow 22/tcp" || $rule == "allow 80/tcp" || $rule == "allow 443/tcp" ]] && continue
        read -ra words <<<"$rule"
        ufw --force delete "${words[@]}" >/dev/null
        changed "ufw-delete $rule"
    done <<<"$rules"

    if ufw status | grep -qx 'Status: active'; then
        ok ufw-enabled
    else
        ufw --force enable >/dev/null
        changed ufw-enabled
    fi
}

swap() {
    local min_kb=1953125 # 2 GB
    local total_kb
    total_kb=$(awk '/^SwapTotal:/ {print $2}' /proc/meminfo)
    if ((total_kb >= min_kb)); then
        ok "swap $((total_kb / 1024)) MiB"
        return
    fi
    if swapon --show=NAME --noheadings | grep -qx /swapfile; then
        swapoff /swapfile
    fi
    rm -f /swapfile
    fallocate -l 2G /swapfile 2>/dev/null || dd if=/dev/zero of=/swapfile bs=1M count=2048 status=none
    chmod 600 /swapfile
    mkswap /swapfile >/dev/null
    swapon /swapfile
    grep -qE '^/swapfile[[:space:]]' /etc/fstab || echo '/swapfile none swap sw 0 0' >>/etc/fstab
    changed "swap /swapfile 2 GiB"
}

clock() {
    if timedatectl status | grep -q 'System clock synchronized: yes'; then
        ok clock-synced
        return
    fi
    timedatectl set-ntp true
    local i
    for i in $(seq 60); do
        timedatectl status | grep -q 'System clock synchronized: yes' && break
        sleep 1
    done
    timedatectl status | grep -q 'System clock synchronized: yes' ||
        fail "NTP is on but the clock is not synchronized yet; run bootstrap.sh again in a few minutes"
    changed clock-synced
}

remote_main() {
    local user=${1:-}
    [[ $EUID -eq 0 ]] || fail "--remote must run as root (sudo)"
    [[ $user =~ $USER_NAME ]] && id "$user" >/dev/null 2>&1 || fail "no such user: $user"
    if [[ $0 == "$REMOTE_PATH" ]]; then
        trap 'rm -f "$REMOTE_PATH"' EXIT
    fi
    docker_engine
    docker_boot
    docker_group "$user"
    daemon_json
    sshd_hardening
    ufw_firewall
    swap
    clock
    echo "bootstrap done on $(hostname): $CHANGED changed"
}

if [[ ${1:-} == --remote ]]; then
    remote_main "${2:-}"
else
    local_main "$@"
fi
