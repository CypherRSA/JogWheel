# Releasing JogWheel (signed updates)

JogWheel only installs updates that are signed with your private key. The app contains the
matching public key, so a forged or altered update fails the check and is never installed,
even if someone gets into your GitHub account.

## One-time setup
1. Create the key pair on your own computer:
   ```bash
   python3 tools/make_keys.py
   ```
   This writes the PRIVATE key to `~/.jogwheel-release.key` and prints the PUBLIC key.
2. Paste the public key into `jogwheel/update_key.py` as `PUBLIC_KEY_HEX`, then commit and push.
3. **Back up the private key** somewhere offline (a USB stick in a drawer). Never commit it,
   email it or paste it into a chat. If you lose it you cannot publish updates; if it leaks,
   anyone can publish updates your users' apps will accept.
4. Turn on two-factor login for your GitHub account.

## Every release
1. Bump `VERSION` in `jogwheel/version.py` and add a section to `CHANGELOG.md`.
2. Commit, push, and wait for the green tick on the Actions tab.
3. Build and sign:
   ```bash
   python3 tools/build_release.py
   ```
   It refuses to run with uncommitted changes, or if `update_key.py` doesn't match your key.
   It creates `dist/jogwheel-X.Y.Z.zip` and `dist/jogwheel-X.Y.Z.zip.sig`.
4. On GitHub: Releases > Draft a new release > tag `vX.Y.Z` (same number as `VERSION`, with the `v`).
   Paste the release notes, **upload both files from `dist/`**, and publish.
5. In a zip-installed copy of JogWheel: Settings > Check for updates. It should say the release
   is signed.

## What protects your users
- **Signature check** on the downloaded zip, before anything is unpacked.
- **Safe unpacking**: no paths that escape the folder, no links, size limits.
- **Test run**: the new code is compiled and imported in a separate process first, and must
  report exactly the version in the release tag and be newer than the installed one.
- **Rollback**: the old version is kept as `jogwheel.previous`. `launcher.py` restores it
  automatically if the new version crashes or doesn't report healthy within 45 seconds, and the
  app then won't offer that same version again unless the user chooses "Try again anyway".
- **Never silent**: users click "Update now"; nothing installs on its own.

## Good to know
- Copies installed with `git clone` are never overwritten by the updater. They are told to run
  `git pull`. Only zip installs get the "Update now" button.
- `launcher.py`, `run.sh` and `install.sh` are not replaced by the updater (they are what makes
  rollback possible). Changes to them need a manual reinstall.
- If an update needs new libraries, the app says so; run `./install.sh` in the JogWheel folder.
- If the private key is ever lost or leaked: make a new key pair, put the new public key in
  `update_key.py`, and ask users to download a fresh zip once. Old apps will keep rejecting
  releases signed with the new key, which is the safe behaviour.

## Testing the updater end to end
Your own git checkout can't test it (by design). Instead:
1. Publish `0.2.0` as above. Download its zip from GitHub and unzip it into a second folder.
2. Run it there (`./install.sh`, then `./run.sh`).
3. Publish `0.2.1`. In the second copy, Settings > Check for updates > Update now > Restart now.

## Automatic multi-OS builds (one push for Linux, macOS, and Windows)
1. Copy the contents of `~/.jogwheel-release.key` into a GitHub Actions repository secret named
   `JOGWHEEL_RELEASE_KEY` (Settings > Secrets and variables > Actions > New repository secret).
2. Bump `VERSION` in `jogwheel/version.py` and update `CHANGELOG.md`.
3. Commit and push to `main`, then create and push the version tag:
   git tag vX.Y.Z
   git push origin vX.Y.Z
4. GitHub Actions (`.github/workflows/release.yml`) automatically runs the test suite, builds and
   signs `jogwheel-X.Y.Z.zip` (for Linux/macOS) and `JogWheel-Setup-X.Y.Z.exe` (one-click Windows
   installer with bundled `ffmpeg.exe`), and attaches all four signed files to the GitHub Release.
