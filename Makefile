# inkdrill: one Makefile, one build folder (DESIGN.md D-6; T-0148 M0).
#   make         checks gd3.pin, then builds every C program into build/
#   make test    the C tests (tests-c/), then the Python suite (tests/)
#   make clean   removes build/
#   make repin   writes gd3.pin from GLYPHDRILL3's commit GD3_SHA (default: its HEAD; a deliberate commit takes it in)
#
# GLYPHDRILL3's sources are compiled at the commit gd3.pin names, taken out of git into build/gd3-<commit>
# (tools/gd3-export.sh) from GD3_REPO, or from a clone of GD3_URL where GD3_REPO lacks it. What GD3_REPO has checked out
# plays no part. They are never committed here and GLYPHDRILL3 is never written. gd3.pin holds the sha256 of every
# GLYPHDRILL3 file the build reads, and every make checks it first and stops naming the files that differ. GD3=<dir>
# builds from a tree of your own instead, under the same check.
CC ?= cc
# the minimum every C program here is compiled and linked with (owner, 2026-11-24, drillgroup PROTOCOL). It stands
# after CFLAGS on every line, so a CFLAGS from the environment (-O2 -g, say) cannot lower it: the last -O wins.
# Each program compiles and links in one cc call, so the linker gets it too. Only test-c-asan sets OPT empty, to
# keep its own -O1 -g.
OPT = -O3 -march=native
CFLAGS ?= -std=c17 -Wall -Wextra -Wpedantic -Werror
B = build
PIN ?= gd3.pin
GD3_REPO ?= ../GLYPHDRILL3
GD3_URL ?= https://github.com/WulfKolbe/GLYPHDRILL3.git
GD3_COMMIT := $(shell sed -n 's/^\# commit \([0-9a-f]*\).*/\1/p' $(PIN))
EXPORT := $(B)/gd3-$(GD3_COMMIT)
GD3 ?= $(EXPORT)
GD3_FILES = src/gd3_adapter.c src/gd3_white.c src/gd3_blocks.c src/gd3_rle.h src/layout/blocks.c src/layout/blocks.h \
            inkcmp/lines.c inkcmp/lines.h inkcmp/white.c inkcmp/white.h inkcmp/page.c inkcmp/page.h
PROGRAMS = $(B)/inkcmp $(B)/inkcmp-selftest-two $(B)/gd3-adapter $(B)/gd3-blocks $(B)/gd3-white $(B)/inkcmp-formula \
           $(B)/libwarp.so $(B)/liblabel.so $(B)/libshape.so $(B)/libaa.so
all: $(PROGRAMS)
$(B):
	mkdir -p $(B)
# the pinned commit's files, out of git; no prerequisite: a commit's files never change
$(addprefix $(EXPORT)/,$(GD3_FILES)) &: | $(B)
	tools/gd3-export.sh $(GD3_REPO) $(GD3_URL) "$(GD3_COMMIT)" $(EXPORT) $(GD3_FILES)
# order-only: runs before every build, does not force a rebuild by itself
$(PROGRAMS): | pin $(B)
# the checksum of the C sources and of gd3.pin. inkcmp carries it (`inkcmp sources`) and the judge refuses one that is
# not its tree's. The marker is named by it: a build/ copied from another tree lacks the name and is built again, however
# new the copy's dates are (2026-12-14: a program of 12-01 judged two commits' gates)
SOURCES := $(shell cat $(sort $(wildcard c/*/*.[ch])) gd3.pin | sha256sum | cut -c1-16)
# a program that says another checksum (copied in alone, beside a right marker) takes the marker with it
ifneq ($(shell $(B)/inkcmp sources 2>/dev/null),$(SOURCES))
$(shell rm -f $(B)/sources-*)
endif
$(PROGRAMS): $(B)/sources-$(SOURCES)
$(B)/sources-$(SOURCES): | $(B)
	@rm -f $(B)/sources-*
	@touch $@
pin: $(addprefix $(GD3)/,$(GD3_FILES))
	@cd $(GD3) && grep -v '^#' $(abspath $(PIN)) | LC_ALL=C sha256sum -c --quiet - || \
	  { echo "make: GLYPHDRILL3 sources in $(GD3) differ from $(PIN) (files above). Take a new version in with 'make repin' and a commit naming the GLYPHDRILL3 commit." >&2; exit 1; }
# the commit line: tools/gd3-commit.sh. By default GD3_REPO's commit GD3_SHA (HEAD), out of git: changes not committed
# there are not seen. With GD3=<dir> given: a checkout's own HEAD, or an export with GD3_SHA=<its commit>
GD3_SHA ?=
repin: | $(B)
ifeq ($(origin GD3),file)
	@c=$$(git -C $(GD3_REPO) rev-parse --verify "$(or $(GD3_SHA),HEAD)^{commit}") && \
	tools/gd3-export.sh $(GD3_REPO) $(GD3_URL) $$c $(B)/gd3-$$c $(GD3_FILES) && $(MAKE) -s repin GD3=$(B)/gd3-$$c GD3_SHA=$$c
else
	@c=$$(tools/gd3-commit.sh $(GD3) "$(GD3_SHA)" $(GD3_REPO) $(GD3_FILES)) && \
	{ echo "# GLYPHDRILL3 files the inkdrill build compiles, at the commit below (Makefile); written by make repin."; \
	   echo "# commit $$c"; \
	   (cd $(GD3) && sha256sum $(GD3_FILES)); } > $(PIN).new && mv $(PIN).new $(PIN)
	@cat $(PIN)
endif

# inkcmp: the C judge (c/inkcmp/CONTRACT.md). Units 1, 3 and 7 (page, white, lines) live in GLYPHDRILL3's inkcmp/
# since its 7941726 (coordinator decision (d), 2026-11-17) and are pinned; glyphs, rules and the CLI live here
GD3INK = $(GD3)/inkcmp
INKCMP = c/inkcmp/inkcmp.c $(GD3INK)/page.c $(GD3INK)/white.c $(GD3INK)/lines.c c/inkcmp/glyphs.c c/inkcmp/glyphtab.c \
         c/inkcmp/rules.c $(GD3)/src/layout/blocks.c
INKCMP_H = $(GD3INK)/page.h $(GD3INK)/white.h $(GD3INK)/lines.h c/inkcmp/glyphs.h c/inkcmp/glyphtab.h $(GD3)/src/layout/blocks.h
$(B)/inkcmp: $(INKCMP) $(INKCMP_H)
	$(CC) $(CFLAGS) $(OPT) -DINKCMP_SOURCES='"$(SOURCES)"' -I$(GD3)/src -I$(GD3INK) -Ic/inkcmp -o $@ $(INKCMP) $(LDFLAGS) -lm
# inkcmp-formula: a formula's readings against its image, by ink (T-0179; inkdrill/formulaink.py is its oracle)
$(B)/inkcmp-formula: c/formula/formula.c
	$(CC) $(CFLAGS) $(OPT) -o $@ $< $(LDFLAGS) -lm
# libwarp.so: the scan judge's line warp (c/warp/warp.c), loaded by inkdrill/scanjudge.py through ctypes; Python's
# own loop stays the fallback and the oracle. No contraction: a fused multiply-add would round apart from Python
$(B)/libwarp.so: c/warp/warp.c
	$(CC) $(CFLAGS) $(OPT) -ffp-contract=off -shared -fPIC -o $@ $< $(LDFLAGS) -lm
# liblabel.so: the scan judge's ink components (c/label/label.c, nest.ink_only's run sweep), through ctypes the same way
$(B)/liblabel.so: c/label/label.c
	$(CC) $(CFLAGS) $(OPT) -shared -fPIC -o $@ $< $(LDFLAGS)
# libaa.so: polygons to anti-aliased coverage for the synthetic pages (c/aa/aa.c), through ctypes the same way
$(B)/libaa.so: c/aa/aa.c
	$(CC) $(CFLAGS) $(OPT) -shared -fPIC -o $@ $< $(LDFLAGS) -lm
# libshape.so: classify.normalise over the scan page's component boxes (c/shape/shape.c), through ctypes the same way
$(B)/libshape.so: c/shape/shape.c
	$(CC) $(CFLAGS) $(OPT) -shared -fPIC -o $@ $< $(LDFLAGS)
$(B)/inkcmp-selftest-two: c/inkcmp/selftest_two.c $(GD3INK)/page.c $(GD3INK)/page.h
	$(CC) $(CFLAGS) $(OPT) -I$(GD3INK) -o $@ c/inkcmp/selftest_two.c $(GD3INK)/page.c $(LDFLAGS)
# the three GLYPHDRILL3 programs inkcmp's byte-identity tests compare with, built from the pinned sources
$(B)/gd3-adapter: $(GD3)/src/gd3_adapter.c
	$(CC) $(CFLAGS) $(OPT) -o $@ $< $(LDFLAGS)
$(B)/gd3-white: $(GD3)/src/gd3_white.c $(GD3)/src/gd3_rle.h
	$(CC) $(CFLAGS) $(OPT) -o $@ $< $(LDFLAGS)
$(B)/gd3-blocks: $(GD3)/src/gd3_blocks.c $(GD3)/src/gd3_rle.h $(GD3)/src/layout/blocks.c $(GD3)/src/layout/blocks.h
	$(CC) $(CFLAGS) $(OPT) -I$(GD3)/src -o $@ $(GD3)/src/gd3_blocks.c $(GD3)/src/layout/blocks.c $(LDFLAGS)

test: test-c test-py
test-c: all
	python3 tests-c/test_inkcmp_load.py
	python3 tests-c/test_inkcmp_blocks.py
	python3 tests-c/test_inkcmp_white.py
	python3 tests-c/test_inkcmp_lines.py
	python3 tests-c/test_inkcmp_glyphs.py
	python3 tests-c/test_inkcmp_stamp.py
	python3 tests-c/test_inkcmp_hint.py
	python3 tests-c/test_label.py
	python3 tests-c/test_warp.py
	python3 tests-c/test_shape.py
	sh tests-c/test_pin.sh
	sh tests-c/test_sources.sh
# in a folder of this run, not the caller's TMPDIR: pdflatex reads every folder above the one it runs in and stops with "No
# such file or directory" where a file vanishes there, as a compiler's ccXXXX.o of another session did (2027-01-01: 19
# of 60 runs with files coming and going one folder up, 9 and 4 of 60 two and three up, 0 of 60 with none)
test-py:
	@d=$(CURDIR)/work/run-files/test-$$$$; mkdir -p $$d && echo "TMPDIR=$$d python3 -m unittest discover -s tests -t ." \
	&& { TMPDIR=$$d python3 -m unittest discover -s tests -t .; r=$$?; rm -rf $$d; exit $$r; }
# the C tests with AddressSanitizer/UBSan builds, then a normal rebuild
ASAN = -O1 -g -std=c17 -Wall -Wextra -Wpedantic -Werror -fsanitize=address,undefined -fno-omit-frame-pointer
test-c-asan:
	$(MAKE) -B CFLAGS="$(ASAN)" OPT= all
	$(MAKE) test-c; status=$$?; $(MAKE) -B all; exit $$status
clean:
	rm -rf $(B)
.PHONY: all pin repin test test-c test-py test-c-asan clean
