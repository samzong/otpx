#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
export MACOSX_DEPLOYMENT_TARGET=13.0 IPHONEOS_DEPLOYMENT_TARGET=16.0
export CARGO_TARGET_DIR="$work/target"

compile() {
    local target=$1 sdk=$2
    local archive="$CARGO_TARGET_DIR/$target/release/libotpx_core.a"
    SDKROOT=$(xcrun --sdk "$sdk" --show-sdk-path) cargo rustc --crate-type staticlib --locked --release \
        -p otpx-core --no-default-features --target "$target"
    local object
    object=$(xcrun ar -t "$archive" | grep '^otpx_core.*\.o$')
    [[ $(echo "$object" | wc -l) -eq 1 ]]
    xcrun ar -p "$archive" "$object" > "$work/$target.o"
    xcrun nm -u "$work/$target.o" > "$work/imports"
    if grep -Ev '^_(bzero|__bzero|memcpy|memset|memcmp|memmove|bcmp|__ashlti3|__lshrti3)$' "$work/imports"; then
        echo "Unexpected imports in $target" >&2
        exit 1
    fi
    xcrun libtool -static -D -o "$work/$target.a" "$work/$target.o"
}

compile aarch64-apple-darwin macosx
compile x86_64-apple-darwin macosx
compile aarch64-apple-ios iphoneos
compile aarch64-apple-ios-sim iphonesimulator
compile x86_64-apple-ios iphonesimulator

mkdir "$work"/{mac,sim,device}
lipo -create "$work"/{aarch64,x86_64}-apple-darwin.a -output "$work/mac/libCOTPX.a"
lipo -create "$work"/{aarch64-apple-ios-sim,x86_64-apple-ios}.a -output "$work/sim/libCOTPX.a"
cp "$work/aarch64-apple-ios.a" "$work/device/libCOTPX.a"
xcodebuild -create-xcframework \
    -library "$work/mac/libCOTPX.a" -headers swift/include \
    -library "$work/sim/libCOTPX.a" -headers swift/include \
    -library "$work/device/libCOTPX.a" -headers swift/include \
    -output "$work/COTPX.xcframework"

python3 - "$work" <<'PY'
import pathlib
import plistlib
import sys
import zipfile

root = pathlib.Path(sys.argv[1])
with zipfile.ZipFile(root / "COTPX.xcframework.zip", "w") as archive:
    for path in sorted((root / "COTPX.xcframework").rglob("*")):
        if path.is_file():
            data = path.read_bytes()
            if path.name == "Info.plist":
                info = plistlib.loads(data)
                info["AvailableLibraries"].sort(key=lambda item: item["LibraryIdentifier"])
                data = plistlib.dumps(info)
            entry = zipfile.ZipInfo(path.relative_to(root).as_posix())
            archive.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED)
PY
mv "$work/COTPX.xcframework.zip" swift/
