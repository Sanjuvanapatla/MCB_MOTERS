"""Build an offline UI + source distribution without local state or signing material."""

import hashlib
import sys
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from shiftpin import models  # noqa: E402

FILES = [
    ".env.example",
    ".gitignore",
    ".dockerignore",
    ".gitattributes",
    "Dockerfile",
    "README.md",
    "compose.yaml",
    "compose.aws.yaml",
    "compose.google.yaml",
    "laptop.py",
    "manage.py",
    "tools/package.py",
    "tools/check_bundle.py",
    "pyproject.toml",
    "requirements.txt",
    "requirements-dev.txt",
    "requirements-production.txt",
    "deploy/Caddyfile",
    "deploy/requirements-linux.lock",
    "shiftpin/schema.sql",
    "shiftpin/apple-app-attest-root.crt",
    "client/.gitignore",
    "client/.metadata",
    "client/analysis_options.yaml",
    "client/pubspec.yaml",
    "client/pubspec.lock",
    "client/android/.gitignore",
    "client/android/build.gradle.kts",
    "client/android/settings.gradle.kts",
    "client/android/gradle.properties",
    "client/android/gradlew",
    "client/android/gradlew.bat",
    "client/android/gradle/wrapper/gradle-wrapper.jar",
    "client/android/gradle/wrapper/gradle-wrapper.properties",
    "client/android/app/build.gradle.kts",
    "client/android/app/proguard-rules.pro",
    "client/ios/.gitignore",
    "client/ios/Flutter/Debug.xcconfig",
    "client/ios/Flutter/Release.xcconfig",
    "client/ios/Flutter/AppFrameworkInfo.plist",
    "client/ios/Runner/Runner-Bridging-Header.h",
    "client/ios/Runner/Info.plist",
    "client/ios/Runner/Assets.xcassets/LaunchImage.imageset/README.md",
    "client/ios/Runner/Runner.entitlements",
    "client/ios/Runner/PrivacyInfo.xcprivacy",
    "client/ios/Runner.xcodeproj/project.pbxproj",
    "Start demo.cmd",
    "Stop demo.cmd",
    "Start laptop test.cmd",
    "Stop laptop test.cmd",
    "Android USB demo.cmd",
]
GLOBS = [
    "docs/*.md",
    "docs/*.png",
    "deploy/iam/*.json",
    "models/*-LICENSE.txt",
    "models/*.onnx",
    "shiftpin/*.py",
    "tests/*.py",
    "client/assets/*.svg",
    "client/assets/*.ttf",
    "client/assets/OFL.txt",
    "client/lib/**/*.dart",
    "client/test/**/*.dart",
    "client/integration_test/**/*.dart",
    "client/web/index.html",
    "client/web/manifest.json",
    "client/web/**/*.png",
    "client/android/app/src/**/*.xml",
    "client/android/app/src/**/*.kt",
    "client/ios/Runner/*.swift",
    "client/ios/RunnerTests/*.swift",
    "client/ios/Runner/Base.lproj/*.storyboard",
    "client/ios/Runner/Assets.xcassets/**/*.png",
    "client/ios/Runner/Assets.xcassets/**/Contents.json",
    "client/ios/Runner.xcodeproj/xcshareddata/xcschemes/*.xcscheme",
    "client/ios/Runner.xcodeproj/project.xcworkspace/contents.xcworkspacedata",
    "client/ios/Runner.xcodeproj/project.xcworkspace/xcshareddata/*",
    "client/ios/Runner.xcworkspace/contents.xcworkspacedata",
    "client/ios/Runner.xcworkspace/xcshareddata/*",
]
WEB_TYPES = {".html", ".js", ".json", ".png", ".wasm", ".frag", ".otf", ".ttf", ".svg", ".bin"}
FORBIDDEN = {
    "var",
    "test-results",
    ".venv",
    "xcuserdata",
    "ephemeral",
    ".git",
    ".env",
    "key.properties",
    "local.properties",
    ".dart_tool",
    "node_modules",
    "build",
}


def files():
    paths = {ROOT / name for name in FILES}
    for pattern in GLOBS:
        paths.update(p for p in ROOT.glob(pattern) if p.is_file())
    for web in ("web-dist", "web-release"):
        base = ROOT / web
        for name in ("index.html", "main.dart.js", "flutter_bootstrap.js", "canvaskit/canvaskit.wasm"):
            if not (base / name).is_file():
                raise RuntimeError(f"Build {web} before packaging.")
        paths.update(
            p
            for p in base.rglob("*")
            if p.is_file() and (p.suffix in WEB_TYPES or p.name in {"NOTICES", "OFL.txt"})
        )
    if (ROOT / "web-dist/main.dart.js").read_bytes() == (ROOT / "web-release/main.dart.js").read_bytes():
        raise RuntimeError("The practice and production clients should be different builds.")
    models.paths()
    for path in sorted(paths):
        name = path.relative_to(ROOT).as_posix()
        if (
            not path.is_file()
            or path.resolve() != path
            or path.is_symlink()
            or set(path.relative_to(ROOT).parts) & FORBIDDEN
            or path.suffix.lower()
            in {".pem", ".key", ".jks", ".sqlite3", ".p8", ".p12", ".log", ".apk", ".aab"}
            or "credentials" in name.lower()
        ):
            raise RuntimeError(f"Unexpected path {name}")
        yield path, name


def main():
    archive = ROOT / "ShiftPin.zip"
    stage = archive.with_suffix(".zip.part")
    try:
        with zipfile.ZipFile(stage, "w") as z:
            for path, name in files():
                entry = zipfile.ZipInfo(str(PurePosixPath("ShiftPin") / name))
                entry.create_system = 3
                entry.external_attr = (0o100755 if path.name == "gradlew" else 0o100644) << 16
                data = path.read_bytes()
                if path.suffix in {".cmd", ".bat"}:
                    data = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
                elif path.name == "gradlew":
                    data = data.replace(b"\r\n", b"\n")
                z.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
        with zipfile.ZipFile(stage) as z:
            if z.testzip() is not None or len(z.namelist()) != len(set(z.namelist())):
                raise RuntimeError("Archive integrity check failed.")
            print(f"Verified {len(z.namelist())} files")
        stage.replace(archive)
        with archive.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        print(f"{archive.name}, {archive.stat().st_size:,} bytes, SHA-256 {digest}")
    finally:
        stage.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
