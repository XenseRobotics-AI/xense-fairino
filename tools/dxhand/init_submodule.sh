#!/usr/bin/env bash
# Initialize or switch DXHand to an explicitly selected local Git + LFS source.
set -euo pipefail

die() { echo "$*" >&2; exit 1; }
[[ $# == 1 && -n "$1" ]] || die "Usage: bash tools/dxhand/init_submodule.sh /path/to/TsenseIV2C-main"
source_dir=$(realpath -e -- "$1")
source_git=$source_dir
if [[ -e "$source_dir/.git" ]]; then source_git=$source_dir/.git; fi
source_git=$(git rev-parse --resolve-git-dir "$source_git")

cd -- "$(dirname -- "$0")/../.."
module=third_party/tsensei_retarget
pin=$(git rev-parse ":$module")
git --git-dir="$source_git" cat-file -e "$pin^{commit}" || die "DXHand source lacks the pinned commit $pin"
[[ $(git ls-remote --get-url "$source_dir") == "$source_dir" ]] || die "Git rewrites the selected DXHand path"

# A deinitialized submodule still has its own remote in .git/modules.
module_git=$(git rev-parse --path-format=absolute --git-path "modules/$module")
if [[ -e "$module/.git" ]]; then module_git=$(git -C "$module" rev-parse --absolute-git-dir); fi
git config --local "submodule.$module.url" "$source_dir"
[[ $(git config --get "submodule.$module.url") == "$source_dir" ]] || die "Unexpected parent submodule URL"

check_source() {
    [[ $(git "$@" remote get-url origin) == "$source_dir" ]] || die "Unexpected DXHand origin"
    local endpoints
    endpoints=$(git "$@" lfs env | sed -nE 's/^Endpoint( \(origin\))?=(.*) \(auth=[^)]*\)$/\2/p')
    [[ -n "$endpoints" ]] || die "Cannot determine the Git LFS endpoint"
    while IFS= read -r endpoint; do
        [[ "$endpoint" == "file://$source_git" ]] || die "Expected file://$source_git, found $endpoint. Check the submodule's Git LFS configuration."
    done <<< "$endpoints"
}

if [[ -d "$module_git" ]]; then
    git --git-dir="$module_git" remote set-url origin "$source_dir"
    check_source --git-dir="$module_git"
    # Name origin explicitly even when a local branch tracks a different remote.
    if ! git --git-dir="$module_git" cat-file -e "$pin^{commit}" 2>/dev/null; then
        GIT_ALLOW_PROTOCOL=file git --git-dir="$module_git" fetch --no-recurse-submodules origin "$pin"
    fi
fi

# On first clone Git creates origin from the checked parent URL. Delay LFS
# transfers until the checked-out revision's effective endpoint is available.
GIT_ALLOW_PROTOCOL=file GIT_LFS_SKIP_SMUDGE=1 git submodule update --init --checkout --no-fetch -- "$module"
check_source -C "$module"
[[ $(git -C "$module" rev-parse HEAD) == "$pin" ]] || die "DXHand checkout differs from the gitlink"
git -C "$module" -c lfs.remote.autodetect=false -c lfs.remote.searchall=false lfs pull origin
git -C "$module" lfs fsck
