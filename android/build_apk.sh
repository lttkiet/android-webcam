#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SDK_ROOT="${ANDROID_SDK_ROOT:-$HOME/.local/android-sdk}"
BUILD_TOOLS="$SDK_ROOT/build-tools/35.0.0"
if [[ ! -d "$BUILD_TOOLS" ]]; then
  BUILD_TOOLS="$SDK_ROOT/build-tools/34.0.0"
fi
PLATFORM_JAR="$SDK_ROOT/platforms/android-34/android.jar"
if command -v javac >/dev/null 2>&1; then
  JAVAC_BIN="javac"
  KEYTOOL_BIN="keytool"
else
  JAVAC_BIN="$HOME/.local/jdk-21/bin/javac"
  KEYTOOL_BIN="$HOME/.local/jdk-21/bin/keytool"
  export JAVA_HOME="$HOME/.local/jdk-21"
  export PATH="$JAVA_HOME/bin:$PATH"
fi

if [[ ! -f "$PLATFORM_JAR" || ! -x "$BUILD_TOOLS/d8" ]]; then
  echo "Android SDK 34 not found at $SDK_ROOT" >&2
  exit 1
fi

OUT_DIR="$SCRIPT_DIR/build"
rm -rf "$OUT_DIR"
mkdir -p "$OUT_DIR/classes" "$OUT_DIR/dex"

# 1. Compile Java sources (Java 8 bytecode)
"$JAVAC_BIN" -source 1.8 -target 1.8 -Xlint:-options \
  -classpath "$PLATFORM_JAR" \
  -d "$OUT_DIR/classes" \
  "$SCRIPT_DIR/src/com/lkultility/androidwebcam/MainActivity.java"

# 2. Convert .class files to Dalvik DEX
"$BUILD_TOOLS/d8" \
  --min-api 24 \
  --lib "$PLATFORM_JAR" \
  --output "$OUT_DIR/dex" \
  "$OUT_DIR/classes/com/lkultility/androidwebcam/"*.class

# 3. Package AndroidManifest.xml into unaligned APK
"$BUILD_TOOLS/aapt2" link \
  -o "$OUT_DIR/unaligned.apk" \
  --manifest "$SCRIPT_DIR/AndroidManifest.xml" \
  -I "$PLATFORM_JAR" \
  --min-sdk-version 24 \
  --target-sdk-version 34

# 4. Add classes.dex to APK
python3 -c 'import zipfile, sys; z = zipfile.ZipFile(sys.argv[1], "a"); z.write(sys.argv[2], "classes.dex"); z.close()' "$OUT_DIR/unaligned.apk" "$OUT_DIR/dex/classes.dex"

# 5. Zipalign
"$BUILD_TOOLS/zipalign" -f 4 "$OUT_DIR/unaligned.apk" "$OUT_DIR/aligned.apk"

# 6. Sign with debug keystore
KEYSTORE="$SCRIPT_DIR/debug.keystore"
if [[ ! -f "$KEYSTORE" ]]; then
  "$KEYTOOL_BIN" -genkeypair -v \
    -keystore "$KEYSTORE" \
    -storepass android -keypass android \
    -alias androiddebugkey \
    -keyalg RSA -keysize 2048 -validity 10000 \
    -dname "CN=Android Debug,O=Android,C=US" >/dev/null 2>&1
fi

"$BUILD_TOOLS/apksigner" sign \
  --ks "$KEYSTORE" \
  --ks-pass pass:android \
  --key-pass pass:android \
  --out "$SCRIPT_DIR/android-webcam.apk" \
  "$OUT_DIR/aligned.apk"

echo "Built: $SCRIPT_DIR/android-webcam.apk"
