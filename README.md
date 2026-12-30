# JogWheel

Tools for working DJs, by Neptune CE. Build harmonic sets from your local music folders, export to your USB or DJ software, and discover curated music channels.

## Download JogWheel

Not familiar with GitHub? Click the link below, scroll down to **Assets**, and download the installer for your computer (you do **not** need the Source code zip files).

- **[Download Latest Stable Release (Recommended)](https://github.com/CypherRSA/JogWheel/releases/latest)**
- [Browse All Releases & Early-Access Betas](https://github.com/CypherRSA/JogWheel/releases)

## Install on Windows (10 / 11)

1. Open the **[Latest Stable Release](https://github.com/CypherRSA/JogWheel/releases/latest)** page.
2. Under **Assets**, click **`JogWheel-Setup-<version>.exe`** (for example, `JogWheel-Setup-0.3.10.exe`). Ignore `Source code (zip)` and `.sig` files.
3. Open the downloaded `.exe` file.
4. If Windows shows a blue *Windows protected your PC* SmartScreen popup, click **More info** and then **Run anyway**. (This happens with new independent apps that do not have a paid Microsoft certificate yet.)
5. Follow the installer prompts. When finished, launch **JogWheel** from your desktop shortcut or Start menu.
6. Your browser will open JogWheel locally at `http://127.0.0.1:8765`. Everything runs on your own computer.

## Updating JogWheel

Once installed, JogWheel can check for updates automatically:
- Open **Settings -> Updates**.
- Choose **Stable (recommended)** for tested releases or **Beta (early access)** to try upcoming features early.
- When an update is ready, click **Update now** and let the installer close and restart JogWheel automatically.

## Features

- **SetSorter**: Click **Add tracks** to pick individual songs or whole folders from anywhere on your computer. Order does not matter. JogWheel analyses key, BPM, and energy, orders the set harmonically, and sets aside tracks that clash instead of forcing them in. Adjust by dragging or pinning, then save or export.
- **Export**: Export your set to rekordbox XML, M3U8 (VirtualDJ, Mixxx, and most players), or CSV, optionally copying tracks to your USB in play order.
- **Library**: Save and reload sets, and build new sets directly from your saved tracks.
- **Find music**: Browse curated music channels and legal stores/downloads.
- **Music log**: Coming soon.

## Install on Linux Mint / Ubuntu

```bash
sudo apt install python3 python3-venv ffmpeg
git clone https://github.com/CypherRSA/JogWheel.git
cd JogWheel
./install.sh
./run.sh
```

JogWheel opens in your browser at `http://127.0.0.1:8765`. It only listens on your own computer.

## Good to Know

- Key and BPM are read from file tags (rekordbox, Engine DJ, Mixed In Key) when present. Missing tags are estimated from the audio automatically and shown with a dotted underline.
- First-time analysis of a large folder can take a while on older laptops, but results are cached so future runs are fast.
- rekordbox cannot read XML directly from a USB for CDJs. Import the XML into rekordbox first, then export to USB from there.
- **Found a bug or have an idea?** Use the built-in form under **Settings -> Feedback & bug reports** inside JogWheel (no GitHub account needed), or open an issue on [GitHub Issues](https://github.com/CypherRSA/JogWheel/issues).


## Support JogWheel

JogWheel is free for working DJs. If it saves you time in the booth, you can support updates and bug fixes on [Ko-fi](https://ko-fi.com/CypherRSA).

## Developing

```bash
.venv/bin/python -m unittest discover -s tests -v
```

See `docs/PORTING.md` for architecture notes, adding export formats, porting, and release workflows.
