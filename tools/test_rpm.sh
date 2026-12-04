#!/usr/bin/env bash
# Smoke test of a built RPM, from a clean extraction (nothing is installed, no root needed).
# Usage: tools/test_rpm.sh <21|22> [path/to/rpm]      (default: the newest dist/hou-cycles-delegate-houdini<N>-*.rpm)
# Checks the file list and the package file, that the plugin's libraries resolve against Houdini <N>, the install and
# removal scriptlets (run against a scratch Houdini directory, never /opt), the Render Settings UI from the extracted
# tree, and a husk render of M00_loads with the extracted tree as the only source of the delegate. Needs Houdini <N>
# (override the install with HFS=...).
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd); N=${1:?Houdini major version, 21 or 22}
HFS=${HFS:-/opt/hfs$N.0}
RPM=${2:-$(ls -t "$ROOT"/dist/hou-cycles-delegate-houdini$N-*.rpm 2>/dev/null | head -1)}
[ -f "$RPM" ] || { echo "no RPM: tools/make_rpm.sh $N"; exit 1; }
WORK=$(mktemp -d); trap 'rm -rf "$WORK"' EXIT
PREFIX=/opt/hou_cycles_delegate/$N; EX=$WORK/root$PREFIX
ok() { echo "ok   $*"; }; die() { echo "FAIL $*" >&2; exit 1; }

mkdir "$WORK/root"; rpm2cpio "$RPM" | (cd "$WORK/root" && cpio -idm --quiet)
VER=$(rpm -qp --qf '%{VERSION}' "$RPM")
[ "$VER" = "$(tr -d '[:space:]' < "$ROOT/VERSION")" ] || die "RPM version $VER differs from VERSION"
ok "extracted $(basename "$RPM") ($VER)"

# 1. file list: only under the prefix, the pieces Houdini needs, the licence texts, no source install packages dir
outside=$(rpm -qpl "$RPM" | grep -v "^$PREFIX" || true); [ -z "$outside" ] || die "files outside $PREFIX: $outside"
for f in houdini/dso/usd_plugins/hdHouCycles.so houdini/dso/usd_plugins/plugInfo.json houdini/dso/usd_plugins/hdHouCycles/resources/plugInfo.json \
         houdini/UsdRenderers.json houdini/soho/parameters/HdHouCyclesPlugin_Global.ds houdini/soho/parameters/HdHouCyclesPlugin_Viewport.ds houdini/soho/parameters/HdHouCyclesGPUPlugin_Viewport.ds \
         packages/hou_cycles_delegate.json licenses/LICENSE licenses/NOTICE licenses/THIRD_PARTY_NOTICES.md; do
  [ -f "$EX/$f" ] || die "missing $f"
done
for id in HdHouCyclesPlugin HdHouCyclesGPUPlugin; do
  grep -q "\"$id\"" "$EX/houdini/dso/usd_plugins/hdHouCycles/resources/plugInfo.json" || die "$id is not in plugInfo.json"
  grep -q "\"$id\"" "$EX/houdini/UsdRenderers.json" || die "$id is not in UsdRenderers.json"
done
[ ! -e "$EX/houdini/packages" ] || die "the build tree's houdini/packages leaked into the RPM"
ls "$EX"/houdini/dso/usd_plugins/hdHouCycles/cycles/lib/* >/dev/null 2>&1 || echo "note: no Cycles kernel files in the package (CPU kernels are linked in)"
ok "file list ($(rpm -qpl "$RPM" | wc -l) entries)"

# 2. the package file
python3 - "$EX/packages/hou_cycles_delegate.json" "$PREFIX" "$VER" <<'PY'
import json, sys
env = {k: v for e in json.load(open(sys.argv[1]))["env"] for k, v in e.items()}
assert env["HOU_CYCLES_DELEGATE_VERSION"] == sys.argv[3], env
assert env["HOUDINI_PATH"] == sys.argv[2] + "/houdini;&", env
PY
ok "package file sets HOUDINI_PATH and HOU_CYCLES_DELEGATE_VERSION"

# 3. every shared library the plugin needs resolves with only Houdini's dsolib
for so in "$EX"/houdini/dso/usd_plugins/hdHouCycles*.so; do
  missing=$(LD_LIBRARY_PATH="$HFS/dsolib" ldd "$so" | grep "not found" || true)
  [ -z "$missing" ] || die "$(basename "$so"): $missing"
done
ok "ldd: no unresolved libraries"

# 4. scriptlets, on a scratch copy of the Houdini directory layout
FAKE=$WORK/hfs$N.0; mkdir -p "$FAKE/packages"
extract() { rpm -qp --qf "%{$1}" "$RPM" | sed "s|/opt/hfs$N.0|$FAKE|g"; }
extract POSTIN > "$WORK/post.sh"; extract PREUN > "$WORK/preun.sh"
LINK=$FAKE/packages/hou_cycles_delegate.json
sh "$WORK/post.sh" 1; [ "$(readlink "$LINK")" = "$PREFIX/packages/hou_cycles_delegate.json" ] || die "install did not link"
sh "$WORK/preun.sh" 1; [ -L "$LINK" ] || die "upgrade removed the link"
sh "$WORK/post.sh" 2; [ -L "$LINK" ] || die "upgrade did not keep the link"
sh "$WORK/preun.sh" 0; [ ! -e "$LINK" ] || die "removal left the link"
ln -s /elsewhere.json "$LINK"; sh "$WORK/preun.sh" 0; [ -L "$LINK" ] || die "removal deleted somebody else's link"; rm "$LINK"
mv "$FAKE" "$FAKE.gone"; sh "$WORK/post.sh" 1 | grep -q HOUDINI_PACKAGE_DIR || die "no hint when Houdini is missing"; mv "$FAKE.gone" "$FAKE"
ok "scriptlets: install, upgrade, removal, foreign link, no Houdini"

# 5. Houdini itself: the UI from the extracted tree, then a render with husk
"$ROOT/tests/run_ui_test.sh" "$HFS" "$EX" >"$WORK/ui.log" 2>&1 || { tail -n 20 "$WORK/ui.log"; die "Render Settings UI check"; }
ok "Render Settings UI (hython)"
cd "$HFS"; set +u; source ./houdini_setup >/dev/null; set -u; cd "$ROOT"
export LD_LIBRARY_PATH="$HFS/dsolib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}" HOUDINI_PACKAGE_SKIP=1
export HOUDINI_PATH="$EX/houdini;&"
husk --renderer HdHouCyclesPlugin -o "$WORK/M00.exr" "$ROOT/tests/scenes/M00_loads/scene.usda" >"$WORK/husk.log" 2>&1 || { tail -n 20 "$WORK/husk.log"; die "husk"; }
hython "$ROOT/tests/scenes/M00_loads/check.py" "$WORK/M00.exr" >/dev/null || die "M00_loads check"
ok "husk renders M00_loads with the extracted delegate"
husk --renderer HdHouCyclesGPUPlugin -o "$WORK/M00_gpu.exr" "$ROOT/tests/scenes/M00_loads/scene.usda" >"$WORK/husk.log" 2>&1 || { tail -n 20 "$WORK/husk.log"; die "husk (Cycles GPU)"; }
hython "$ROOT/tests/scenes/M00_loads/check.py" "$WORK/M00_gpu.exr" >/dev/null || die "M00_loads check (Cycles GPU)"
ok "husk renders M00_loads with Cycles GPU from the extracted delegate"
# the HDK helper, loaded with dlopen: nothing else tells whether it resolves in a clean tree
husk --renderer HdHouCyclesPlugin -o "$WORK/field.exr" "$ROOT/tests/scenes/M05_houdini_field/scene.usda" >"$WORK/husk.log" 2>&1 || { tail -n 20 "$WORK/husk.log"; die "husk (field)"; }
hython "$ROOT/tests/scenes/M05_houdini_field/check.py" "$WORK/field.exr" >/dev/null || die "M05_houdini_field check: the helper did not read the .bgeo.sc"
ok "husk reads a .bgeo.sc with the extracted helper"
echo "RPM smoke test passed: $(basename "$RPM") on Houdini $N"
