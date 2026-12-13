# Changelog

## Unreleased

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
