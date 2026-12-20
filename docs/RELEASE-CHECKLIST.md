# Release verification

## v1.0.1
- Native frame and compact layout; test resizing from all edges, Windows Snap left/right/top, maximize/restore, Win + arrow shortcuts, 100–200% scaling and secondary monitors.
- Verify close during a scan requests cancellation and keeps the window open until the operation finishes.
- Automated UI tests use fake data in Chromium and do not verify Windows shell Snap.

## v1.0.0

## Completed
- 33 isolated fixture tests passed during development.
- Native Windows 11 x64 build completed: 32 fixture tests passed, one symlink test skipped (creation unavailable).
- Author confirmed the v1.0.0 application works on Windows, including the final review and results dialogs.
- Versioned portable packaging with executable SHA-256 and generated dependency notices.
- Author-approved source-available license.

## Before/after distribution
- Review the bundled third-party notices and distribution terms.
- Verify the exact distributed executable against its SHA-256 checksum.
- Run the Windows CI build and simulated Chromium UI tests.
- Further test Windows 10, multiple DPI scales, and a clean Windows machine without Python.
- Capture native screenshots with no personal paths or data.
- Use disposable fixtures for destructive regression testing; do not use personal data or valuable Recycle Bin contents.

The executable is unsigned. Native smoke tests were performed on the author's Windows 11 PC, not on every supported system. Synthetic fixture tests and simulated UI tests do not establish real-world application compatibility or performance.
