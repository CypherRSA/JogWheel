def mk(name, key, bpm, e, path=None):
    return {"path": path or "/m/" + name, "name": name, "artist": "", "duration": 200,
            "key": key, "key_src": "tag", "bpm": bpm, "bpm_src": "tag",
            "rms": e, "centroid": e, "onset": e}
