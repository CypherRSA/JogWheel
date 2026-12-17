# Changelog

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
