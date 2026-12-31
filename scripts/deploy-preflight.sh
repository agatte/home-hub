#!/usr/bin/env bash
# Embed this read-only selector verbatim in owner handoffs, even on older hosts.
# After fetching origin/master and reading health, capture stdout as the base.
# A base equal to target means verify only. Never run deployment effects then.
select_deploy_start() (
    fail_start() { echo "STOP before deployment: $*" >&2; exit 4; }
    (( $# >= 2 )) || fail_start "expected target and live backend startup"
    local target=$1 startup=$2 head marker tracking pair matched=no
    local sha='^[0-9a-f]{40}$'
    shift 2
    [[ $target =~ $sha && $startup =~ $sha ]] || fail_start "invalid target or backend startup"
    head=$(git rev-parse --verify HEAD) || fail_start "cannot read HEAD"
    marker=$(cat .last-deployed-sha) || fail_start "cannot read deployment marker"
    tracking=$(git rev-parse --verify refs/remotes/origin/master) || fail_start "missing origin/master"
    echo "Checkout $head | marker $marker | startup $startup | tracking $tracking" >&2
    [[ $head == "$marker" ]] || fail_start "checkout and marker disagree; reconcile interrupted work"
    [[ $head == "$target" && $startup == "$target" ]] && matched=yes
    for pair in "$@"; do
        [[ $pair =~ ^[0-9a-f]{40}:[0-9a-f]{40}$ ]] || fail_start "invalid reviewed checkout:startup pair"
        [[ $pair == "$head:$startup" ]] && matched=yes
    done
    [[ $matched == yes ]] || fail_start "unreviewed checkout or backend startup; review this exact pair"
    if [[ $head == "$target" ]]; then
        echo "Target already recorded. Verify health and feature results without redeploying." >&2
    else
        [[ $tracking == "$target" ]] || fail_start "origin/master changed; review a new target"
        git merge-base --is-ancestor "$head" "$target" || fail_start "target is not a fast-forward"
    fi
    printf '%s\n' "$head"
)
