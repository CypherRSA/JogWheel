# JogWheel

Tools for working DJs, by Neptune CE. Linux first, built to port to Windows and Android.

- **SetSorter** builds a set from a folder of tracks: harmonic keys, safe tempo changes, an energy arc low to high (or reverse, or peak in the middle). Tracks that clash are set aside, not forced in. Tweak by dragging, then export.
- **Export** to rekordbox XML, M3U8 (VirtualDJ, Mixxx and most players) or CSV, optionally copying the tracks to your USB in play order. Engine DJ, Serato and Traktor are planned.
- **Find music**: legal stores, free artist downloads, DJ pools and how to get exclusives.
- **Music log**: coming soon.

## Install (Linux Mint / Ubuntu)
```bash
sudo apt install python3 python3-venv ffmpeg
git clone https://github.com/CypherRSA/JogWheel.git
cd jogwheel
./install.sh
./run.sh
```
JogWheel opens in your browser at `http://127.0.0.1:8765`. It only listens on your own computer.

## Notes
- Key and BPM are read from file tags (rekordbox, Engine DJ, Mixed In Key) when present. Otherwise they are estimated from the audio, which is less reliable and is marked with a dotted underline.
- The first analysis of a folder is slow on older laptops. Results are cached.
- rekordbox cannot read the XML directly from a USB for CDJs. Import the XML into rekordbox, then export to USB from there.

## Developing
```bash
python3 -m unittest discover -s tests -v
```
See `docs/PORTING.md` for the architecture, adding export formats, porting, and releasing updates.

Before the first release, set `GITHUB_REPO` in `jogwheel/version.py` so the updater knows where to look, and add a LICENSE file of your choice.
