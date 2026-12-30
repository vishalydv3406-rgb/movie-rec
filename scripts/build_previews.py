"""Build 30s clips for Bach BWV 988 (1741 first edition), Open Goldberg CC0 recording.
Run manually with httpx and imageio-ffmpeg. Apple supplies catalog metadata only.
"""

import json
import re
import subprocess
from pathlib import Path

import httpx
import imageio_ffmpeg

ASSETS = Path(__file__).resolve().parents[1] / "backend" / "assets"
ARTIST = "Kimiko Ishizaka"
ALBUM = 1162185845


def movement(title):
    name = title.split(": ", 1)[-1].lower()
    if name == "aria":
        return 1
    if name.startswith("aria da capo"):
        return 32
    m = re.match(r"variatio (\d+)\b", name)
    return int(m[1]) + 1 if m else None


def build(client):
    def get(url, **params):
        response = client.get(url, params=params)
        response.raise_for_status()
        return response.json()

    pages = get(
        "https://commons.wikimedia.org/w/api.php",
        action="query",
        format="json",
        generator="allpages",
        gapnamespace=6,
        gapprefix="Goldberg Variations ",
        gaplimit=40,
        prop="imageinfo",
        iiprop="url|extmetadata",
    )["query"]["pages"]
    files = {}
    for page in pages.values():
        match = re.fullmatch(r"File:Goldberg Variations (\d\d) (.+)\.ogg", page["title"])
        if not match or movement(match[2]) != int(match[1]):
            continue
        info = page["imageinfo"][0]
        meta = info["extmetadata"]
        if meta["Artist"]["value"] != "Composer: Johann Sebastian Bach; Performer: " + ARTIST:
            continue
        if meta["LicenseShortName"]["value"] != "CC0" and not (
            meta["LicenseShortName"]["value"] == "Public domain" and meta["Copyrighted"]["value"] == "False"
        ):
            continue
        url = info["url"].split("?")[0]
        if not url.startswith("https://upload.wikimedia.org/wikipedia/commons/"):
            continue
        files[int(match[1])] = (url, page["pageid"])
    tracks = get("https://itunes.apple.com/lookup", id=ALBUM, country="IN", entity="song", limit=60)[
        "results"
    ]
    clips = ASSETS / "clips"
    clips.mkdir(exist_ok=True)
    manifest = {}
    for t in tracks:
        if t.get("kind") != "song" or t.get("collectionId") != ALBUM or t["artistName"] != ARTIST:
            continue
        name = t["trackName"]
        n = movement(name)
        if n not in files or not name.startswith("Goldberg Variations, BWV 988: "):
            continue
        url, page_id = files[n]
        target = clips / f"{n:02}.mp3"
        if not target.exists():
            print("Preparing", n, flush=True)
            audio = client.get(url)
            audio.raise_for_status()
            if not audio.content.startswith(b"OggS"):
                raise ValueError("Expected Ogg audio")
            clip = subprocess.run(
                [
                    imageio_ffmpeg.get_ffmpeg_exe(),
                    "-loglevel",
                    "error",
                    "-f",
                    "ogg",
                    "-i",
                    "pipe:0",
                    "-t",
                    "30",
                    "-af",
                    "afade=t=out:st=29:d=1",
                    "-map_metadata",
                    "-1",
                    "-b:a",
                    "96k",
                    "-f",
                    "mp3",
                    "pipe:1",
                ],
                input=audio.content,
                capture_output=True,
                check=True,
            )
            if not 359000 < len(clip.stdout) < 363000:
                raise ValueError("Unexpected clip length")
            target.write_bytes(clip.stdout)
        manifest[str(t["trackId"])] = dict(
            number=n, title=name, page=page_id, minutes=round(t["trackTimeMillis"] / 60000, 1)
        )
    if not manifest:
        raise ValueError("No verified recordings")
    (ASSETS / "previews.js").write_text(
        "window.bachClips = " + json.dumps(manifest, indent=2) + ";\n", encoding="utf8"
    )
    print(len(manifest), "clips")


if __name__ == "__main__":
    with httpx.Client(
        timeout=45, headers={"User-Agent": "VishalRangmanch/1.0 (https://movie-rec-weld.vercel.app/)"}
    ) as http:
        build(http)
