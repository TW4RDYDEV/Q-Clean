# Q-Clean

**A lightweight Windows cleanup utility by [TWARDY](https://github.com/TW4RDYDEV).**

Recover disk space by reviewing and removing temporary files and selected caches. Q-Clean runs locally, with no account, telemetry or background service.

## Preview

![Q-Clean in dark mode, after a scan](docs/images/q-clean.webp)

*Screenshot from the original v1.0.0 release. v1.0.1 uses the native Windows title bar and a responsive layout.*

## Download

Download the latest Windows x64 ZIP from [Releases](https://github.com/TW4RDYDEV/Q-Clean/releases), extract it and run `Q-Clean.exe`.

- Windows x64; tested by the author on Windows 11.
- Microsoft Edge [WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/) required.
- Python is not required for the portable executable.
- The executable is unsigned. Verify the included SHA-256 checksum; do not disable Windows security protections.

## How it works

1. Select the categories you want to clean and click **Scan selected**.
2. Inspect the estimated data and file counts. Click **Clean selected → Review files** to search, filter and inspect the exact regular-file candidates.
3. Return to confirmation and type `CLEAN` to permanently delete eligible files.
4. Review the cleanup summary, including removed data, skipped files, category totals and observed drive-space change.

The Recycle Bin is reviewed separately by per-drive item counts and sizes; you can inspect its actual contents in Windows Explorer.

## Cleanup categories

| Category | What is targeted |
|---|---|
| User temporary files | Local Temp files older than 24 hours |
| Windows temporary files | Windows Temp files older than 24 hours; administrator access required |
| Recycle Bin | Current user's fixed-drive bins; explicit selection |
| Browser cache | Chrome, Edge, Brave and Firefox; running browsers are skipped |
| DirectX shader cache | D3DSCache files older than 7 days |
| Thumbnail cache | Windows thumbnail databases older than 7 days |
| Archived crash reports | Windows Error Reporting archives older than 14 days |

Q-Clean does **not** target personal Documents, Downloads, browser history, cookies, saved passwords, bookmarks, registry settings, Windows Update stores or Prefetch.

## Built for control

- Native Windows resizing, maximize/restore and Snap (when enabled in Windows settings).

- Scan before deletion, explicit confirmation and a detailed cleanup summary.
- Known cleanup locations, file-metadata rechecks and safeguards against reparse points and hard links.
- No forced unlocking, automatic administrator elevation or permission changes.
- Light, dark and system appearance; reduced-motion and reduced-transparency support.
- Background cleanup workers keep the interface responsive.

**Deletion is permanent.** Close applications and review your selection. Cancel stops subsequent operations, but cannot restore deleted data. Some caches rebuild and may temporarily slow applications or games. Logical bytes removed can differ from the observed free-space change. Q-Clean is a disk-space utility, not an FPS booster. Avoid modifying targeted directories during cleanup.

## Build from source

Install 64-bit [Python 3.12](https://www.python.org/downloads/) and WebView2 on Windows. Clone or download the repository.

- `Run-Q-Clean.bat` — create a local environment and run the application.
- `Build-Q-Clean.bat` — run the fixture tests and build a portable executable.

The build produces `dist/Q-Clean.exe`, a versioned Windows ZIP and `dist/SHA256SUMS.txt`.

### Tests

```powershell
python -m unittest discover -s tests -v
node --test tools/test_preview_mock.cjs
```

See the [changelog](CHANGELOG.md) and [verification notes](docs/RELEASE-CHECKLIST.md). The Windows CI workflow builds and tests the application without automatically publishing releases.

## License

[Q-Clean Source-Available License 1.0](LICENSE). Free lawful use and private modifications are permitted; redistribution and rebranding are restricted, with an exception for contribution forks. This is source-available software, not an OSI-approved open-source project. Third-party components retain their own licenses.
