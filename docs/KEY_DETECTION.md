# Key detection

JogWheel reads a track's key from its file tags when it has one. When it does not, it estimates the
key from the audio. This page explains the estimate, how sure it is, and how to check it on your
own music. Everything runs on your computer.

## What changed in the estimate

The old method averaged a chromagram and compared it with classical-music templates. In dance
music that goes wrong in predictable ways: the kick and sub-bass dominate, short FFTs cannot tell
low notes apart, tuning is ignored, and the answer never says how sure it is.

The new detector (`jogwheel/core/keydetect.py`):

1. Uses a long FFT (0.74 s) so low notes are resolved, and counts only tonal peaks, so drums and
   noise mostly drop out.
2. Counts the bass (50 to 250 Hz) and the rest of the spectrum separately, then combines them,
   because in house and techno the bass note is usually the tonic.
3. Measures the track's tuning and corrects for it.
4. Lets three families of key templates vote.
5. Reports a confidence from 0 to 1: the chance that the key it chose, or one that mixes with it,
   is right, reduced when different parts of the track disagree.

If the new detector fails for any reason, the old one runs instead, so analysis never stops.

## How the confidence is used

In the ordering, an estimated key counts for between half and full weight, rising with its
confidence. Two limits matter on top of that:

| Confidence | Shown as | Effect |
|---|---|---|
| 70% and above | key with a dotted underline | Save tags may write the key into your file |
| 55% to 70% | same | Save tags will not write the key; it is still used in the ordering |
| below 55% | amber key with a question mark | never flags a clash or sets a track aside on its own; the transition says "key unsure, check by ear" |

Keys read from file tags count as fully trusted. Keys saved by JogWheel after you confirm them are
tags from then on.

The first time you analyse a folder after updating, keys estimated by the old detector are checked
again (once). The BPM is not recomputed. You can cancel at any time and it continues next time.

## Check it on your own music

The tool only reads. It changes no files, and it reads a copy of Mixxx's database.

```bash
cd ~/Desktop/JogWheel
.venv/bin/python tools/keycheck.py ~/Music/1 --mixxx
```

Each track shows the key from the file tags (tag), Mixxx (mx), the old detector (old) and the new
one (new, with its confidence). Marks compare each with the best reference for that track:
`=` same key, `~` mixes with it, `X` clashes. A summary at the end counts them.

Over SSH from a phone, run it in the background so a dropped connection does not stop it:

```bash
nohup nice -n 10 .venv/bin/python tools/keycheck.py ~/Music/1 --mixxx > ~/keycheck.txt 2>&1 &
cat ~/keycheck.txt
```

For a proper test, write down the true key of tracks you are sure about (Beatport shows it, or
use your ear) in a plain text file, one per line, and add `--truth truth.csv`:

```
Before The Hunt.mp3,9A
Deeper Than Your Deep (Axine Mix),8B
```

## Turning it off

If the new detector ever misbehaves on your music, run JogWheel with the old one:

```bash
JOGWHEEL_KEY_ENGINE=classic ./run.sh
```

Keys already analysed are kept as they are. To redo them, raise `KEY_VERSION` in
`jogwheel/core/analysis.py` by one.

## What was tested, and what was not

Real labelled dance music was not available, so the detector was tested on 96 synthetic dance
tracks with known keys, made to be unkind (loud sub-bass, a kick tuned to the wrong note, noisy
hats, plucked and sustained basslines, detuned synths, passing notes). On those, with the final
settings:

| | exact key | right or mixes with the true key |
|---|---|---|
| old detector | 59% | 88% |
| new detector | 74% | 99% |

Building sets of 20 tracks from related keys and judging them against the true keys, the new
detector halved the real clashes (9% to 5% of transitions) and raised the share of smooth
transitions from 71% to 77%.

Known limits:

* The most common remaining error is mixing up a major key with its relative minor, for example
  C major and A minor. They share every note. They are compatible on the wheel, but a wrong
  letter turns a perfect neighbour into a "diagonal" move, so some risky transitions remain.
* Looped music can honestly be heard either way. Do not treat the letter as certain.
* Confidence numbers were calibrated on synthetic tracks. On real music the numbers may be higher
  or lower than they should be, which is what `tools/keycheck.py` is for.
* Songs that change key, or have no harmony at all, get low confidence by design.
