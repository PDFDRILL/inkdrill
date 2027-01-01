#!/bin/sh
# gd3.pin, both sides (T-0148 M0): the real pin passes; a copy with one hash changed stops make with
# exit != 0 and names the file. The copy lives in build/ (removed by make clean); GLYPHDRILL3 is not touched.
set -u
cd "$(dirname "$0")/.."
fail=0
if make -s pin >/dev/null 2>build/pin-ok.err; then
  echo "test_pin accepting side: ok"
else
  echo "test_pin accepting side: FAIL (the committed gd3.pin does not match)"; cat build/pin-ok.err; fail=1
fi
# change the first hex digit of the hash of src/layout/blocks.c
awk '!/^#/ && $2 == "src/layout/blocks.c" { c = substr($1, 1, 1); $1 = (c == "0" ? "1" : "0") substr($1, 2); print $1 "  " $2; next } { print }' \
  gd3.pin > build/pin-red.pin
if make -s pin PIN=build/pin-red.pin >build/pin-red.out 2>&1; then
  echo "test_pin red side: FAIL (make accepted a changed pin)"; fail=1
elif grep -q 'src/layout/blocks.c: FAILED' build/pin-red.out && grep -q 'differ from build/pin-red.pin' build/pin-red.out; then
  echo "test_pin red side: ok (make stopped and named src/layout/blocks.c)"
else
  echo "test_pin red side: FAIL (stopped, but did not name the file)"; cat build/pin-red.out; fail=1
fi
# the sources come out of git at the pinned commit: a repository whose checkout holds other files gives the same ones, and
# one without the commit is not used (a clone of GD3_URL is)
sha=$(sed -n 's/^# commit \([0-9a-f]*\).*/\1/p' gd3.pin)
files=$(awk '!/^#/ { print $2 }' gd3.pin)
src=${GD3_REPO:-../GLYPHDRILL3}
git -C "$src" cat-file -e "$sha^{commit}" 2>/dev/null || src=build/gd3-repo
rm -rf build/pin-t; mkdir -p build/pin-t
git clone -q --no-checkout "$src" build/pin-t/moved 2>build/pin-t/err && mkdir -p build/pin-t/moved/inkcmp && echo other > build/pin-t/moved/inkcmp/lines.c
git init -q build/pin-t/none
for repo in moved none; do
  if tools/gd3-export.sh build/pin-t/$repo "$(cd "$src" && pwd)" "$sha" build/pin-t/out-$repo $files 2>>build/pin-t/err &&
     (cd build/pin-t/out-$repo && grep -v '^#' ../../../gd3.pin | LC_ALL=C sha256sum -c --quiet - ); then
    echo "test_pin export from a repository ($repo): ok"
  else
    echo "test_pin export from a repository ($repo): FAIL"; cat build/pin-t/err; fail=1
  fi
done
if tools/gd3-export.sh build/pin-t/none "$(cd "$src" && pwd)" 0123456789012345678901234567890123456789 build/pin-t/out-bad $files 2>/dev/null || [ -e build/pin-t/out-bad ]; then
  echo "test_pin export of an unknown commit: FAIL"; fail=1
else
  echo "test_pin export of an unknown commit: ok (refused)"
fi
rm -rf build/pin-t
rm -f build/pin-ok.err build/pin-red.pin build/pin-red.out
exit $fail
