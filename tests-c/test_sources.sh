#!/bin/sh
# the program is this tree's (2026-12-14): make builds nothing twice, and builds again where build/ came from another tree,
# however new its dates are. The other tree is played by the marker's name: build/ is as a copy would leave it
set -u
cd "$(dirname "$0")/.."
fail=0
m=$(ls build/sources-*)
if [ "$(build/inkcmp sources)" = "${m#build/sources-}" ]; then echo "test_sources the program names its sources: ok"
else echo "test_sources the program names its sources: FAIL ($(build/inkcmp sources), $m)"; fail=1; fi
if make -n build/inkcmp | grep -q -- '-o build/inkcmp '; then echo "test_sources built once: FAIL"; fail=1
else echo "test_sources built once: ok"; fi
mv "$m" build/sources-0000000000000000; touch build/inkcmp
if make -n build/inkcmp | grep -q -- '-o build/inkcmp '; then echo "test_sources a copied build is built again: ok"
else echo "test_sources a copied build is built again: FAIL"; fail=1; fi
mv build/sources-0000000000000000 "$m"; touch build/inkcmp
# another program alone, beside the right marker
mv build/inkcmp build/inkcmp.own; printf '#!/bin/sh\necho 0123456789abcdef\n' > build/inkcmp; chmod +x build/inkcmp
if make -n build/inkcmp | grep -q -- '-o build/inkcmp '; then echo "test_sources another program beside the marker is built again: ok"
else echo "test_sources another program beside the marker is built again: FAIL"; fail=1; fi
mv build/inkcmp.own build/inkcmp; : > "$m"; touch build/gd3-* build/inkcmp*
exit $fail
