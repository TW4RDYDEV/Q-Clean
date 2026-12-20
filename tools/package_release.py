"""Assemble a versioned distribution from the locally built Windows executable."""
import hashlib
import importlib.metadata as metadata
from pathlib import Path
import platform
import sys
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from qclean import __version__


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def notices():
    chunks = ["Q-Clean third-party inventory (installed build environment).",
              "Third-party components retain their respective licenses. This inventory may include build-only dependencies.",
              "Review included notices before distributing; this is not a legal compliance audit.", ""]
    for dist in sorted(metadata.distributions(), key=lambda d: (d.metadata.get("Name") or "").lower()):
        name = dist.metadata.get("Name", "unknown")
        chunks += [f"=== {name} {dist.version} ===", f"License: {dist.metadata.get('License-Expression') or dist.metadata.get('License') or 'See package license'}"]
        for entry in dist.files or ():
            # License texts are read from package metadata only, not arbitrary runtime files.
            path = Path(str(entry))
            filename = path.name.lower()
            if any(part.endswith(".dist-info") for part in path.parts) and (filename.startswith(("license", "copying", "notice")) or "licenses" in path.parts):
                try:
                    chunks.append(f"--- {entry} ---\n" + dist.locate_file(entry).read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    chunks.append(f"Unable to read {entry}; review distribution metadata.")
        chunks.append("")
    chunks += ["Microsoft Edge WebView2 Runtime is a separate Microsoft component, not included in this archive."]
    return "\n".join(chunks)


def main():
    if platform.system() != "Windows":
        raise SystemExit("Windows distribution must be built on Windows.")
    dist = ROOT / "dist"
    exe = dist / "Q-Clean.exe"
    if not exe.is_file():
        raise SystemExit("Build Q-Clean.exe before packaging.")
    if platform.machine().lower() not in ("amd64", "x86_64"):
        raise SystemExit("This release package expects 64-bit x86 Windows.")
    notice = dist / "THIRD-PARTY-NOTICES.txt"
    notice.write_text(notices(), encoding="utf-8")
    checks = dist / "SHA256SUMS.txt"
    checks.write_text(digest(exe) + "  Q-Clean.exe\n", encoding="ascii")
    archive = dist / f"Q-Clean-v{__version__}-windows-x64.zip"
    with ZipFile(archive, "w", ZIP_DEFLATED) as z:
        for path in (exe, notice, checks, ROOT / "LICENSE", ROOT / "README.md"):
            z.write(path, path.name)
    with ZipFile(archive) as z:
        if z.testzip():
            raise SystemExit("Archive integrity check failed.")
    print(f"Release package: {archive}")
    print(f"SHA-256: {digest(exe)}")


if __name__ == "__main__":
    main()
