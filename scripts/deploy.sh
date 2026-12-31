#!/usr/bin/env bash
#
# Home Hub deployment script.
#
# Synchronizes production explicitly from origin/master, rebuilds/reinstalls
# based on what actually changed since the last successful deploy, and restarts
# systemd user services as needed. Run on the Latitude (production machine),
# typically after `git push` from the dev machine.
#
# State: tracks the last-deployed SHA in .last-deployed-sha (gitignored,
# repo root). This makes the script idempotent against an already fast-forwarded
# checkout and against re-runs after a partial failure.
#
# Usage:
#   ./scripts/deploy.sh
#   ./scripts/deploy.sh --expected-target <lowercase full 40-hex commit SHA>
# Exact-target mode requires the fetched origin/master to match on every
# execution, including self-reexec. A failed reexec can leave HEAD advanced but
# .last-deployed-sha unchanged; a future broker must reconcile both separately.
# This is not a lock or an atomicity guarantee against concurrent Git writers.
#
# On backend restart or health-check failure, the script rolls back to the
# previously-deployed SHA, re-runs the same install / rebuild steps,
# and restarts again. Recovery is best-effort — if rollback also fails,
# the script exits 2 and the system is left in a broken state for
# manual recovery. Auto-rollback only fires when LAST_DEPLOYED is
# known; first-time deploys exit 1 like before with no rollback path.
#
# Exit codes:
#   0 — recorded (possibly with service warnings) or already up-to-date
#   1 — backend failed and rolled back, or no prior deploy was recorded
#   2 — deploy AND rollback failed; system is broken, manual recovery needed
#   3 — lifecycle hold blocks deployment (Travel / RETURNING_HOME)
#   4 — invalid arguments or production Git contract (including target mismatch)
# Other failed stages retain the command's exit code, which can overlap the
# above. Follow the reported stage and recovery outcome, not the code alone.

set -euo pipefail

# Parse the entire invocation before any Git mutation. Keep the no-argument
# operator path; exact-target callers may supply only this one strict option.
EXPECTED_TARGET=""
if (( $# != 0 )); then
    if (( $# != 2 )) || [[ "$1" != "--expected-target" ]] \
            || [[ ! "$2" =~ ^[0123456789abcdef]{40}$ ]]; then
        echo "Usage: $0 [--expected-target <lowercase full 40-hex commit SHA>]" >&2
        exit 4
    fi
    EXPECTED_TARGET="$2"
fi

# Ensure systemctl --user works when invoked over SSH (SSH sessions don't
# always inherit the DBus session bus address from the desktop session).
export XDG_RUNTIME_DIR="/run/user/$(id -u)"
export DBUS_SESSION_BUS_ADDRESS="unix:path=$XDG_RUNTIME_DIR/bus"

# Move to repo root regardless of where this script was invoked from.
cd "$(dirname "$0")/.."

TRAVEL_MARKER="$HOME/.local/state/home-hub/travel-mode"
RETURNING_HOME_MARKER="$HOME/.local/state/home-hub/returning-home"
if [[ -f "$TRAVEL_MARKER" ]]; then
    echo "Travel Mode is active; refusing deploy/restart while this host is away." >&2
    echo "Use HomeHub Return Home first." >&2
    exit 3
fi
if [[ -f "$RETURNING_HOME_MARKER" ]]; then
    echo "Return Home is still reconciling; refusing deploy/restart in RETURNING_HOME." >&2
    echo "Finish or retry HomeHub Return Home first." >&2
    exit 3
fi

# Synchronize explicitly from the permanent production remote before reading
# deployment state. The Latitude checkout is intentionally pinned to the last
# deployed SHA between releases; only this script may advance the working tree.
# Reject local tracked edits, wrong-branch checkouts, missing/upstream drift, and
# local-only commits instead of silently deploying an ambiguous production tree.
START_HEAD=$(git rev-parse HEAD)
CURRENT_BRANCH=$(git symbolic-ref --quiet --short HEAD || true)
if [[ "$CURRENT_BRANCH" != "master" ]]; then
    echo "Production checkout must be on master (found: ${CURRENT_BRANCH:-detached})." >&2
    exit 4
fi
if ! git remote get-url origin >/dev/null 2>&1; then
    echo "Production checkout is missing the permanent origin remote." >&2
    exit 4
fi
UPSTREAM=$(git rev-parse --abbrev-ref --symbolic-full-name '@{u}' 2>/dev/null || true)
if [[ "$UPSTREAM" != "origin/master" ]]; then
    echo "Production master must track origin/master (found: ${UPSTREAM:-none})." >&2
    exit 4
fi
if ! git diff --quiet || ! git diff --cached --quiet; then
    echo "Production checkout has tracked local changes; refusing deployment." >&2
    exit 4
fi

git fetch --prune origin
if ! SELECTED_TARGET=$(git rev-parse --verify --quiet 'refs/remotes/origin/master^{commit}'); then
    echo "origin/master is unavailable after fetch; refusing deployment." >&2
    exit 4
fi
if [[ -n "$EXPECTED_TARGET" && "$SELECTED_TARGET" != "$EXPECTED_TARGET" ]]; then
    echo "Fetched origin/master ($SELECTED_TARGET) does not match expected target ($EXPECTED_TARGET); refusing deployment." >&2
    echo "Stop here. Check HEAD and .last-deployed-sha separately before preparing a new reviewed release." >&2
    exit 4
fi
if ! git merge-base --is-ancestor "$START_HEAD" "$SELECTED_TARGET"; then
    echo "Production HEAD is not an ancestor of origin/master; local/divergent commits require manual review." >&2
    exit 4
fi
# Use the selected commit even if another writer moves the remote-tracking ref.
git merge --ff-only "$SELECTED_TARGET"
NEW_HEAD=$(git rev-parse HEAD)
if [[ "$NEW_HEAD" != "$SELECTED_TARGET" ]]; then
    echo "Production HEAD ($NEW_HEAD) does not match selected target ($SELECTED_TARGET); refusing deployment effects." >&2
    exit 4
fi
if [[ "$START_HEAD" != "$NEW_HEAD" ]] \
        && ! git diff --quiet "$START_HEAD" "$NEW_HEAD" -- scripts/deploy.sh; then
    echo "deploy.sh changed during remote synchronization; re-executing updated script..."
    # Preserve --expected-target so the updated body must revalidate the same
    # approved SHA after fetching again. No-argument runs retain tip-following.
    exec bash ./scripts/deploy.sh "$@"
fi

MARKER=".last-deployed-sha"

# Read the last-deployed SHA from the marker file. Empty if missing or
# the recorded SHA is no longer in git history (force-push / fresh clone).
LAST_DEPLOYED=""
if [[ -f "$MARKER" ]]; then
    candidate=$(cat "$MARKER" | tr -d '[:space:]')
    if [[ "$candidate" =~ ^[0123456789abcdef]{40}$ ]] && git cat-file -e "${candidate}^{commit}" 2>/dev/null; then
        LAST_DEPLOYED="$candidate"
    else
        echo "Warning: $MARKER does not name an available commit SHA; treating as full rebuild."
    fi
fi

if [[ -n "$LAST_DEPLOYED" && "$LAST_DEPLOYED" == "$NEW_HEAD" ]]; then
    echo "The deployment marker already records ${NEW_HEAD:0:7}. No installs, builds or restarts ran."
    echo "Service health was not checked. Verify running services and review any prior warnings."
    exit 0
fi

RESTART_BACKEND=0
RESTART_AMBIENT=0
RESTART_LATITUDE_STREAMING=0
RESTART_TUNNEL=0
RESTART_GUEST_GATEWAY=0
INSTALL_KIOSK_RECYCLE=0
INSTALL_HOST_CONTROL=0
INSTALL_PYTHON_DEPS=0
INSTALL_FRONTEND_DEPS=0
REBUILD_FRONTEND=0

# Keep the failing command's exit status. This path never initiates recovery.
stage_failed() {
    local status="${2:-$?}"
    echo "Stopped during $1 (exit $status). Automatic rollback was not attempted." >&2
    echo "Check HEAD, .last-deployed-sha and service state before another attempt." >&2
    exit "$status"
}

# A here-string avoids a producer SIGPIPE under pipefail when grep finds
# an early match in a long diff. Include both ends of moved paths below.
changed() {
    local status=0
    grep -qE "$1" <<< "$CHANGED" || status=$?
    # Only grep status 1 means no match. A search error cannot skip required work.
    if (( status > 1 )); then
        stage_failed "changed file selection" "$status"
    fi
    return "$status"
}

build_frontend() (
    cd frontend-svelte || return $?
    local version=build/_app/version.json previous="" current
    if [[ -f "$version" ]]; then
        previous=$(<"$version") || return $?
    fi
    npm run build || return $?
    # The static adapter emits index.html and a new SvelteKit version per build.
    # A successful command alone cannot distinguish a leftover bundle.
    if [[ ! -s build/index.html || ! -s "$version" ]]; then
        echo "Frontend build did not produce the static dashboard or version file." >&2
        return 1
    fi
    current=$(<"$version") || return $?
    if [[ "$current" == "$previous" ]]; then
        echo "Frontend build did not refresh the static dashboard." >&2
        return 1
    fi
)

if [[ -z "$LAST_DEPLOYED" ]]; then
    # First-time deploy on this machine (or marker was reset). Rebuild
    # everything and reinstall deps to guarantee a clean state.
    echo "First-time deploy at ${NEW_HEAD:0:7} — rebuilding everything"
    echo
    echo "→ Reinstalling Python deps..."
    ./venv/bin/pip install -r requirements.txt || stage_failed "Python dependency installation"
    echo "→ Running npm install..."
    (cd frontend-svelte && npm install) || stage_failed "frontend dependency installation"
    REBUILD_FRONTEND=1
    RESTART_BACKEND=1
    RESTART_AMBIENT=1
    RESTART_LATITUDE_STREAMING=1
    RESTART_TUNNEL=1
    RESTART_GUEST_GATEWAY=1
    INSTALL_KIOSK_RECYCLE=1
    INSTALL_HOST_CONTROL=1
else
    echo "Deploying ${LAST_DEPLOYED:0:7} → ${NEW_HEAD:0:7}"
    echo

    CHANGED=$(git diff --name-only --no-renames "$LAST_DEPLOYED" "$NEW_HEAD") || stage_failed "release comparison"
    echo "Changed files:"
    echo "$CHANGED" | sed 's/^/  /'
    echo

    if changed '^requirements\.txt$'; then
        echo "→ requirements.txt changed; reinstalling Python deps..."
        ./venv/bin/pip install -r requirements.txt || stage_failed "Python dependency installation"
        INSTALL_PYTHON_DEPS=1
        RESTART_BACKEND=1
    fi

    if changed '^frontend-svelte/(package\.json|package-lock\.json)$'; then
        echo "→ frontend package manifest changed; running npm install..."
        (cd frontend-svelte && npm install) || stage_failed "frontend dependency installation"
        INSTALL_FRONTEND_DEPS=1
        REBUILD_FRONTEND=1
    fi

    if changed '^"?frontend-svelte/((src|static)/|((svelte|vite)\.config\.js|jsconfig\.json)$)'; then
        REBUILD_FRONTEND=1
    fi

    if changed '^(scripts/recycle-kiosk\.sh|deployment/home-hub-kiosk-recycle\.(service|timer))$'; then
        INSTALL_KIOSK_RECYCLE=1
    fi

    if changed '^(scripts/homehub-hostctl\.sh|deployment/home-hub(-return\.desktop|\.service|-tunnel\.service|-guest-gateway\.service|-latitude-streaming\.service|-ambient\.service|-kiosk-recycle\.(service|timer)))$'; then
        INSTALL_HOST_CONTROL=1
    fi

    if changed '^(backend/|run\.py$)'; then
        RESTART_BACKEND=1
    fi

    if changed '^backend/services/pc_agent/ambient_monitor\.py$'; then
        RESTART_AMBIENT=1
    fi

    if changed '^(backend/services/pc_agent/latitude_streaming_detector\.py|deployment/home-hub-latitude-streaming\.service)$'; then
        RESTART_LATITUDE_STREAMING=1
    fi

    # Tunnel proxy is its own uvicorn process — restart when its sources
    # or the auth gate it relies on change.
    if changed '^backend/api/(tunnel_proxy|auth)\.py$'; then
        RESTART_TUNNEL=1
    fi

    # Guest gateway is a separate loopback uvicorn process. Once installed,
    # keep it on the same deployed source/config as the main backend.
    if changed '^(backend/api/guest_gateway\.py|backend/config\.py|deployment/home-hub-guest-gateway\.service)$'; then
        RESTART_GUEST_GATEWAY=1
    fi
fi

if [[ "$REBUILD_FRONTEND" == "1" ]]; then
    echo "→ Rebuilding frontend..."
    build_frontend || stage_failed "frontend build"
    # Frontend is served by the backend — restart it so the kiosk sees
    # a new build_id and auto-reloads via WebSocket.
    RESTART_BACKEND=1
fi

# Both directions use HTTP liveness. A degraded 200 still needs separate
# post-deploy checks. Bound a stalled connection or response by the same budget.
poll_health() {
    local label="$1" deadline=$((SECONDS + 20)) remaining code
    local last="No HTTP response arrived." status
    while (( SECONDS < deadline )); do
        sleep 1 || { echo "$label /health check interrupted." >&2; return 1; }
        remaining=$((deadline - SECONDS))
        (( remaining > 0 )) || break
        if code=$(curl -s --connect-timeout "$remaining" --max-time "$remaining" \
                --output /dev/null --write-out '%{http_code}' http://localhost:8000/health); then
            if [[ "$code" == 2?? ]]; then
                echo "  ✓ $label responded (HTTP $code)"
                return 0
            fi
            last="The last response was HTTP $code."
        else
            status=$?
            case "$status" in
                7) last="The last request could not connect (curl 7)." ;;
                28) last="The last request timed out (curl 28)." ;;
                *) last="The last request failed (curl exit $status)." ;;
            esac
        fi
    done
    echo "$label failed /health after 20 seconds. $last" >&2
    return 1
}

restart_backend() {
    local label="$1"
    systemctl --user restart home-hub.service || {
        echo "$label — home-hub.service restart failed (systemctl exit $?). Skipped /health." >&2
        return 1
    }
    poll_health "$label"
}

# Preserve best-effort service policy, but surface incomplete checks and
# failed restarts again in the final deployment or recovery result.
SERVICE_WARNINGS=""
service_warning() {
    echo "Warning for $1. $2." >&2
    SERVICE_WARNINGS="${SERVICE_WARNINGS:+$SERVICE_WARNINGS, }$1"
}

unit_installed() {
    local unit="$1" inventory status=0
    if ! inventory=$(systemctl --user list-unit-files "$unit" --no-pager); then
        service_warning "$unit" "Skipped restart because systemd could not check installation"
        return 1
    fi
    grep -qF "$unit" <<< "$inventory" || status=$?
    case "$status" in
        0) return 0 ;;
        1) echo "  ($unit not installed — see deployment/$unit)" ;;
        *) service_warning "$unit" "Skipped restart because grep could not search the service list (exit $status)" ;;
    esac
    return 1
}

# Roll back to the last known good SHA, re-run any install / rebuild
# steps the original deploy ran (so dependencies and frontend bundle
# match the previous code), restart, and verify health. Returns 0 on
# successful recovery, 1 if recovery itself failed.
rollback() {
    local target="$1"
    echo
    echo "↩ Rolling back to ${target:0:7}..."

    # set -e is suppressed inside functions called from `if` contexts,
    # so we explicitly check each step that can fail. A failed reset or
    # rebuild leaves the system in worse shape than the failed deploy
    # did; abort the rollback path immediately and let the caller exit 2.
    if ! git reset --hard "$target"; then
        echo "✗ git reset --hard failed during rollback"
        return 1
    fi
    local restored_head
    if ! restored_head=$(git rev-parse HEAD) || [[ "$restored_head" != "$target" ]]; then
        echo "Checkout does not match the rollback target." >&2
        return 1
    fi

    if [[ "$INSTALL_HOST_CONTROL" == "1" ]]; then
        if ! install_host_control; then
            echo "host-control asset sync failed during rollback"
            return 1
        fi
    fi

    # Replay only the installs that ran. Recovery must not depend on a second
    # successful search of the release diff after the checkout is restored.
    if [[ "$INSTALL_PYTHON_DEPS" == "1" ]]; then
        echo "→ Reinstalling Python deps (rollback)..."
        if ! ./venv/bin/pip install -r requirements.txt; then
            echo "✗ pip install failed during rollback"
            return 1
        fi
    fi
    if [[ "$INSTALL_FRONTEND_DEPS" == "1" ]]; then
        echo "→ Running npm install (rollback)..."
        if ! (cd frontend-svelte && npm install); then
            echo "✗ npm install failed during rollback"
            return 1
        fi
    fi
    if [[ "$REBUILD_FRONTEND" == "1" ]]; then
        echo "→ Rebuilding frontend (rollback)..."
        if ! build_frontend; then
            echo "✗ npm run build failed during rollback"
            return 1
        fi
    fi

    echo "→ Restarting home-hub.service (rollback)..."
    if restart_backend "Backend (post-rollback)"; then
        # Restart ambient_monitor too if the original deploy did — its
        # source has been reverted along with everything else. A failure
        # here doesn't fail the rollback (no health check on ambient).
        if [[ "$RESTART_AMBIENT" == "1" ]]; then
            echo "→ Restarting home-hub-ambient.service (rollback)..."
            systemctl --user try-restart home-hub-ambient.service || \
                service_warning home-hub-ambient.service "Rollback restart failed"
        fi
        if [[ "$RESTART_LATITUDE_STREAMING" == "1" ]]; then
            restart_latitude_streaming "rollback"
        fi
        if [[ "$RESTART_GUEST_GATEWAY" == "1" ]]; then
            restart_guest_gateway "rollback"
        fi
        return 0
    fi

    return 1
}

restart_latitude_streaming() {
    local suffix="${1:-}"
    local action=restart
    unit_installed home-hub-latitude-streaming.service || return 0
    if [[ "$suffix" == "rollback" ]]; then
        # Recovery must not start a detector that was stopped before deployment.
        action=try-restart
        echo "→ Restarting home-hub-latitude-streaming.service (rollback)..."
    else
        echo "→ Restarting home-hub-latitude-streaming.service..."
    fi
    systemctl --user "$action" home-hub-latitude-streaming.service || \
        service_warning home-hub-latitude-streaming.service "Service restart failed"
}

restart_guest_gateway() {
    local suffix="${1:-}" activity
    unit_installed home-hub-guest-gateway.service || return 0
    # Installation and activation are separate gates. Do not implicitly expose
    # the guest service before its public ingress is explicitly authorized.
    if ! activity=$(systemctl --user is-active home-hub-guest-gateway.service); then
        case "$activity" in
            inactive) echo "  (home-hub-guest-gateway.service is inactive. Leaving it stopped.)" ;;
            failed) service_warning home-hub-guest-gateway.service "Service already failed. Leaving it stopped" ;;
            *) service_warning home-hub-guest-gateway.service "Skipped restart because systemd could not check activity" ;;
        esac
        return 0
    fi
    if [[ -n "$suffix" ]]; then
        echo "→ Restarting home-hub-guest-gateway.service (${suffix})..."
    else
        echo "→ Restarting home-hub-guest-gateway.service..."
    fi
    systemctl --user restart home-hub-guest-gateway.service || \
        service_warning home-hub-guest-gateway.service "Service restart failed"
}

install_host_control() {
    echo "→ Syncing HomeHub host-control assets..."
    mkdir -p "$HOME/.config/systemd/user" "$HOME/.local/share/applications" || return $?
    for unit in home-hub.service home-hub-tunnel.service home-hub-guest-gateway.service home-hub-latitude-streaming.service home-hub-ambient.service home-hub-kiosk-recycle.service home-hub-kiosk-recycle.timer; do
        if [[ -f "deployment/$unit" ]]; then
            cp "deployment/$unit" "$HOME/.config/systemd/user/$unit" || return $?
        fi
    done
    if [[ -f deployment/home-hub-return.desktop ]]; then
        cp deployment/home-hub-return.desktop "$HOME/.local/share/applications/home-hub-return.desktop" || return $?
        chmod 0644 "$HOME/.local/share/applications/home-hub-return.desktop" || return $?
    fi
    chmod +x scripts/homehub-hostctl.sh || return $?
    systemctl --user daemon-reload || return $?
}

install_kiosk_recycle_timer() {
    if [[ ! -f deployment/home-hub-kiosk-recycle.service || ! -f deployment/home-hub-kiosk-recycle.timer ]]; then
        echo "  (kiosk recycle units not present in this checkout; skipping)"
        return 0
    fi

    echo "→ Installing home-hub-kiosk-recycle.timer..."
    mkdir -p "$HOME/.config/systemd/user" || return $?
    cp deployment/home-hub-kiosk-recycle.service "$HOME/.config/systemd/user/" || return $?
    cp deployment/home-hub-kiosk-recycle.timer "$HOME/.config/systemd/user/" || return $?
    chmod +x scripts/recycle-kiosk.sh || return $?
    systemctl --user daemon-reload || return $?
    systemctl --user enable --now home-hub-kiosk-recycle.timer
}

if [[ "$INSTALL_HOST_CONTROL" == "1" ]]; then
    install_host_control || stage_failed "host-control installation"
fi
if [[ "$RESTART_BACKEND" == "1" ]]; then
    echo "→ Restarting home-hub.service (systemd --user)..."
    if ! restart_backend "Backend"; then
        if [[ -n "$LAST_DEPLOYED" ]]; then
            if rollback "$LAST_DEPLOYED"; then
                echo
                if [[ -n "$SERVICE_WARNINGS" ]]; then
                    echo "↩ Rolled back to ${LAST_DEPLOYED:0:7} with warnings. Verify $SERVICE_WARNINGS."
                else
                    echo "↩ Rolled back to ${LAST_DEPLOYED:0:7} (deploy of ${NEW_HEAD:0:7} failed)."
                fi
                # Marker is unchanged — still points at LAST_DEPLOYED — so
                # the next deploy will diff cleanly from the rollback target.
                exit 1
            fi
            echo
            echo "✗✗ Both deploy AND rollback failed. System is in an inconsistent state."
            echo "    Stop here. Check the checkout, deployment marker and services before manual recovery."
            exit 2
        fi

        echo
        echo "(No prior deploy recorded — nothing to roll back to.)"
        exit 1
    fi
fi

if [[ "$RESTART_AMBIENT" == "1" ]]; then
    echo "→ Restarting home-hub-ambient.service..."
    systemctl --user try-restart home-hub-ambient.service || stage_failed "home-hub-ambient.service restart"
fi

if [[ "$RESTART_LATITUDE_STREAMING" == "1" ]]; then
    restart_latitude_streaming
fi

if [[ "$RESTART_GUEST_GATEWAY" == "1" ]]; then
    restart_guest_gateway
fi

if [[ "$RESTART_TUNNEL" == "1" ]]; then
    # Best-effort: home-hub-tunnel.service is a one-time manual install
    # (see deployment/home-hub-tunnel.service). If it isn't installed yet,
    # skip cleanly so deploy doesn't fail on Latitudes pre-Phase 5.
    if unit_installed home-hub-tunnel.service; then
        echo "→ Restarting home-hub-tunnel.service..."
        systemctl --user restart home-hub-tunnel.service || \
            service_warning home-hub-tunnel.service "Service restart failed"
    fi
fi

# Do not enable a previously stopped timer before backend recovery is ruled out.
if [[ "$INSTALL_KIOSK_RECYCLE" == "1" ]]; then
    install_kiosk_recycle_timer || stage_failed "kiosk timer installation"
fi

# Record the applied release. Optional service warnings still need verification.
echo "$NEW_HEAD" > "$MARKER" || stage_failed "deployment marker update"

echo
if [[ -n "$SERVICE_WARNINGS" ]]; then
    echo "Deployment recorded with warnings. Verify $SERVICE_WARNINGS before accepting this release."
else
    echo "✓ Deploy complete."
fi
