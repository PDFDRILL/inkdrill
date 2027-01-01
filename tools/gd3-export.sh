#!/bin/sh
# GLYPHDRILL3's files at one commit, for the build: gd3-export.sh REPO URL SHA DIR FILE...
# DIR gets the FILEs of commit SHA out of git (git archive), from REPO where that commit is there, else from a clone of
# URL kept beside DIR (<dir of DIR>/gd3-repo). What REPO has checked out, changed or not, plays no part (coordinator
# 2027-01-01: a moved checkout stopped the build, and a moved pin would have changed the judge).
# DIR appears whole or not at all. REPO is never written.
set -eu
repo=$1 url=$2 sha=$3 dir=$4; shift 4
[ -n "$sha" ] || { echo "gd3-export: the pin names no commit" >&2; exit 1; }
if ! git -C "$repo" cat-file -e "$sha^{commit}" 2>/dev/null; then
  repo=$(dirname "$dir")/gd3-repo
  [ -d "$repo" ] || git clone -q --bare "$url" "$repo" || {
    echo "gd3-export: no GLYPHDRILL3 with commit $sha: name a repository that has it, make GD3_REPO=<dir>" >&2; exit 1; }
  git -C "$repo" cat-file -e "$sha^{commit}" 2>/dev/null || git -C "$repo" fetch -q "$url" '+refs/heads/*:refs/heads/*'
  git -C "$repo" cat-file -e "$sha^{commit}" 2>/dev/null || { echo "gd3-export: $sha is no commit of $url" >&2; exit 1; }
fi
new=$dir.new
rm -rf "$new"
mkdir -p "$new"
git -C "$repo" archive -o "$(cd "$new" && pwd)/gd3.tar" "$sha" -- "$@"
tar -xf "$new/gd3.tar" -C "$new"
rm -f "$new/gd3.tar"
rm -rf "$dir"
mv "$new" "$dir"
