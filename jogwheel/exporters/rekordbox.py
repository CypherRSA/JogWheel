"""rekordbox collection XML (the format rekordbox itself imports/exports)."""
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote

from ..core.keys import camelot_to_name
from ..version import VERSION

KIND = {".mp3": "MP3 File", ".wav": "WAV File", ".flac": "FLAC File", ".m4a": "M4A File",
        ".aac": "AAC File", ".aiff": "AIFF File", ".aif": "AIFF File", ".ogg": "OGG File",
        ".opus": "OPUS File"}


def _location(path):
    p = Path(path).as_posix()
    if not p.startswith("/"):
        p = "/" + p  # windows: C:/Music -> /C:/Music
    return "file://localhost" + quote(p, safe="/:")


def write(items, set_name, out_dir, relative):
    root = ET.Element("DJ_PLAYLISTS", Version="1.0.0")
    ET.SubElement(root, "PRODUCT", Name="JogWheel", Version=VERSION, Company="Neptune CE")
    coll = ET.SubElement(root, "COLLECTION", Entries=str(len(items)))
    for it in items:
        p = Path(it["export_path"])
        attrs = {
            "TrackID": str(it["n"]), "Name": it["name"], "Artist": it.get("artist", ""),
            "Kind": KIND.get(p.suffix.lower(), "Audio File"),
            "Size": str(p.stat().st_size if p.exists() else 0),
            "TotalTime": str(int(it.get("duration") or 0)),
            "Location": _location(p),
        }
        if it.get("bpm"):
            attrs["AverageBpm"] = f"{it['bpm']:.2f}"
        if it.get("key"):
            attrs["Tonality"] = camelot_to_name(it["key"])
        ET.SubElement(coll, "TRACK", attrs)
    pls = ET.SubElement(root, "PLAYLISTS")
    top = ET.SubElement(pls, "NODE", Type="0", Name="ROOT", Count="1")
    node = ET.SubElement(top, "NODE", Name=set_name, Type="1", KeyType="0", Entries=str(len(items)))
    for it in items:
        ET.SubElement(node, "TRACK", Key=str(it["n"]))
    ET.indent(root)
    path = Path(out_dir) / "rekordbox.xml"
    ET.ElementTree(root).write(path, encoding="UTF-8", xml_declaration=True)
    return [path]
