#!/bin/bash
# The GLYPHDRILL3 commit a pin names, for `make repin`: <sha> <date> "<subject>".
#   gd3-commit.sh GD3 SHA REPO FILE...
# A checkout (GD3 is its repository's own top level; SHA empty): its HEAD, and the pinned FILEs must have no
# uncommitted changes. git is never asked below a checkout's top level: an export inside another repository (inkdrill's
# work/run-files) answered with that repository's commit on 2026-11-29.
# An export (git archive, no .git of its own): SHA names the commit it was archived from, and every pinned FILE must
# equal that commit's blob in REPO (a GLYPHDRILL3 checkout, read only). Anything else is refused (exit 1).
set -u
gd3=$1 sha=$2 repo=$3; shift 3
top=$(git -C "$gd3" rev-parse --show-toplevel 2>/dev/null || true)
if [ -z "$sha" ]; then
  if [ -n "$top" ] && [ "$(realpath "$top")" = "$(realpath "$gd3")" ]; then
    git -C "$gd3" diff --quiet HEAD -- "$@" || {
      echo "make repin: $gd3 has uncommitted changes in the pinned files; pin a commit, not a working tree" >&2; exit 1; }
    git -C "$gd3" log -1 --format='%H %ad "%s"' --date=short
    exit
  fi
  echo "make repin: $gd3 is no checkout's top level; for an export name its commit: make repin GD3=$gd3 GD3_SHA=<sha>" >&2
  exit 1
fi
full=$(git -C "$repo" rev-parse --verify --quiet "$sha^{commit}") || {
  echo "make repin: $sha is no commit in $repo (GD3_REPO)" >&2; exit 1; }
for f in "$@"; do
  cmp -s "$gd3/$f" <(git -C "$repo" show "$full:$f" 2>/dev/null) || {
    echo "make repin: $gd3/$f is not $f of $sha in $repo; the export is not that commit" >&2; exit 1; }
done
git -C "$repo" log -1 --format='%H %ad "%s"' --date=short "$full"
