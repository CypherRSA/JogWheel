# Changelog

## 0.3.6

### Windows TLS Certificates & YouTube Download Fallbacks
- Bundled `certifi` root CA certificates (`platforms.ssl_context()`) for GitHub update checks, installer downloads, and feedback submissions on Windows installations with minimal system certificate stores.
- Added `android_vr` and `ios` player-client fallbacks, preferred `m4a` audio streams, optional `cookies.txt` support in the JogWheel config folder, and clearer network/VPN messages when downloading tracks.

## 0.3.5

### Bundled FFmpeg Fix for Windows
- Fixed `ffmpeg.exe` resolution in PyInstaller `_internal/bin` bundles and passed `ffmpeg_location` directly to `yt-dlp` so track downloads and MP3 conversions work out of the box on Windows.

## 0.3.4

### Windows Packaging Fix
- Fixed top-level package import in `jogwheel/windows_entry.py` so the packaged Windows executable (`JogWheel.exe`) launches cleanly without relative-import errors.

## 0.3.3

### Windows One-Click Installer, Cross-Platform Updates & In-App Feedback
- Added a standalone Windows desktop entry point (`jogwheel/windows_entry.py`) with single-instance window reuse, bundled `ffmpeg.exe` resolution, and an Inno Setup one-click installer (`JogWheel-Setup-0.3.3.exe`).
- Extended the signed in-app updater and GitHub Actions release pipeline so pushing a single version tag builds, signs, and publishes updates for Linux, macOS, and Windows together.
- Added an in-app **Feedback & bug reports** form in Settings so DJs can send bug reports and feature suggestions with scrubbed system diagnostics without needing a GitHub account.

## 0.3.2

### Find Music & Persistent Deck Player
- Added live per-track download and conversion status (`Starting`, `Downloading`, `Queued`, `Converting`) with percentage progress and one-click cancel next to each upload.
- Added pre-download **Preview** and post-download **Play** controls using the JogWheel deck player with HTTP byte-range streaming.
- Made audio playback persist seamlessly without restarting across page navigation, docking inline on the origin screen and floating at the bottom-right everywhere else (with row highlighting, smooth scroll-to-track on **Back**, a floating download progress card, and a universal floating **Back** / **Top** pill when scrolled past the page header).
- Added automatic client fallback, isolated per-download cache/temp directories, fail-fast timeouts, and clear messages for DRM-protected or blocked streams so simultaneous downloads complete reliably.

## 0.3.1

### Fixes & Safety
- Fixed AIFF tag writing (`mutagen.aiff.AIFF`) to preserve the `FORM....AIFF` container structure, added automatic tag backups with one-click Undo, two-step confirmation before writing tags, and distinct saved-tag indicators.
- Fixed pinned-slot local search in SetSorter Pro (`_local_search_pinned`) so tracks optimize smoothly around locked anchor slots.
- Fixed Find music MP3 downloads (`download_track`) by loading user config properly, isolating parallel downloads in per-track temp directories, and labeling output accurately as Best VBR MP3 (~245 kbps).
- Streamed `/api/audio` responses in 64 KB chunks to reduce memory usage and added two-step confirmation before clearing the analysis cache.

## 0.3.0

### SetSorter Pro & Audio Preview
- Pinned anchor tracks: lock key tracks into specific set positions so automatic re-ordering routes around them.
- Save detected Key and BPM tags directly back into your MP3, M4A, FLAC, OGG, or AIFF file metadata.
- Custom JogWheel deck preview player with a spinning platter, animated equalizer bars, scrub bar, and HTTP byte-range streaming.

### Library
- New **Library** page with **Saved sets** (save, reload, or delete ordered sets) and **My tracks** (search previously analysed tracks and build new sets directly).

### Interface & Settings
- Auto-hiding icon sidebar with hover reveal, pin toggle, and crisp SVG icons across all screens.
- Unified dark-card layout and centered page framing across Home, SetSorter, Library, Music log, Find music, and Settings.
- Simple and Advanced Settings modes with Detailed debug diagnostics and one-click app reset.

## 0.2.0

### Safer updates
- Releases are signed. JogWheel checks the signature before installing and refuses anything unsigned, altered or forged.
- The new version is tested in a separate process before it replaces the old one, and must be newer than what you have.
- The previous version is kept, and `launcher.py` puts it back automatically if the new version crashes or doesn't start.
- Unsafe update files (escaping paths, links, zip bombs) are rejected; interrupted installs recover on the next start.
- Clear messages for no release yet, no internet, or GitHub rate limits. "Restart now" button after updating.
- Release tools: `tools/make_keys.py` and `tools/build_release.py` (see `docs/RELEASING.md`).

### SetSorter
- Ordering is much faster: a 99-track set used to take many minutes and now takes a few seconds, with the same quality of result.
- The progress screen shows the track being read, how many were remembered from last time, elapsed time and time left.
- A small badge shows progress when you leave the SetSorter page, and tells you when your set is ready.
- Cancel button. Tracks analysed so far are kept, so the next run picks up where it stopped.
- A page reload during analysis picks the running job back up.

### Find music
- Added a curated, permission-based Channels section (`Jaiv'Arena` and `Audio Collective Network`) with channel logos, instant catalog search, parallel MP3 downloads with overall and per-track progress, and already-downloaded tracking.
- Redesigned Find music stores, pools, and channels into responsive cards.

### Tests
- Tests for signing (RFC 8032 vectors), every update failure case, launcher rollback, job cancellation and large sets.

## 0.1.1

### Fixed
- Corrected clash detection when arranging short DJ sets.
- Fixed USB exports so outdated files are replaced even when their sizes match.
- Corrected the Linux installation instructions to use the proper directory capitalization.
- Added automatic cleanup of completed and failed background jobs after 10 minutes, while preserving running jobs.

### Tests
- Added regression tests for short-set ordering and USB file replacement.
- Added tests for background-job retention and cleanup.

## 0.1.0
- Welcome page (DJ name, location) and main menu.
- SetSorter: orders tracks by key, tempo and energy; sets aside tracks that clash; edit by drag, arrows, remove and add back.
- Export to rekordbox XML, M3U8 (VirtualDJ, Mixxx, most players) and CSV, with optional copy of the tracks to a USB drive.
- Find music: directory of legal stores, free downloads, DJ pools, and ways to get exclusives.
- Music log: placeholder, coming soon.
- In-app update check and install from GitHub Releases.
