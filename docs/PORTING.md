# Porting and maintaining JogWheel

JogWheel is built in layers so each new platform only replaces the thin outer ones.

| Layer | Where | Platform-specific? |
|---|---|---|
| Core engine (tags, key/BPM, ordering, clash handling) | `jogwheel/core/` | No. Pure Python. |
| Exporters (rekordbox XML, M3U8, CSV) | `jogwheel/exporters/` | No. |
| Updater | `jogwheel/updater.py` | No (needs write access to the app folder). |
| OS glue: config/cache folders, USB drive detection | `jogwheel/platforms.py` | **Yes. One file.** |
| Interface | `jogwheel/ui/` (HTML, CSS, JS) | No. Runs in any browser or WebView. |
| Local server | `jogwheel/server.py` | No. |

## Windows (next)
The code already has Windows branches for config folders and USB detection, and CI runs the tests on Windows.
Remaining work:
1. Try `py -m pip install -r requirements.txt` then `py -m jogwheel`; fix anything that breaks (librosa installs fine on Windows).
2. Add a `run.bat` and an installer (PyInstaller or Briefcase) so DJs don't need Python.
3. Test USB detection with a real stick. Only `DRIVE_REMOVABLE` drives are listed; external hard drives report as fixed, so the "Another folder" option covers them.
4. Updates: the zip updater works on a plain folder install. For a PyInstaller build, switch `updater.py` to download the new installer instead.

## Android
The UI can be reused inside a WebView, but three things need real work:
1. **Audio analysis.** librosa/numpy are heavy on phones. Plan: on Android read key/BPM from tags and from Rekordbox/Engine databases (which is JogWheel's core job anyway), and skip on-device audio analysis or run it as an optional cloud step.
2. **USB access.** Android needs the Storage Access Framework. Implement `removable_drives()` and file copy for it in `platforms.py`.
3. **Packaging.** Options: Chaquopy (run this Python core in an Android app), or rewrite `core/` and `exporters/` in Kotlin and keep the same JSON API so `ui/` is untouched. The JSON API in `server.py` is the contract to preserve.

## Adding an export format
Write `fn(items, set_name, out_dir, relative)` in `jogwheel/exporters/`, return the paths written, and add an entry to `FORMATS`. Set `status` to `"ready"`. The UI picks it up automatically.
Planned but not built: Engine DJ (writes to Engine's SQLite library), Serato crates, Traktor NML.

## Releasing an update
1. Bump `VERSION` in `jogwheel/version.py` and add a line to `CHANGELOG.md`.
2. Commit and push.
3. On GitHub: Releases > Draft a new release > tag `v0.1.1` (must be higher than the old one) > Publish.
4. Users see "Update available" in the app. GitHub attaches the source zip automatically; the updater downloads it.
If `requirements.txt` changed, the app tells users to run `./install.sh` again.
