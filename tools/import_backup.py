"""Build the archive's data folder from the 2020 forum backup.

The backup holds two archives: ``parsed`` (the forum as JSON) and ``crawl``
(the rendered phpBB pages). This copies the JSON and pulls from the crawl
what the JSON lacks:

- attachment files, named ``files/<id>.<ext>``;
- avatars and smilies;
- attachments listed below a post rather than inside it, which ``parsed``
  dropped, saved per post id in ``attachments.json``.

Usage::

    python tools/import_backup.py --parsed <parsed dir> --crawl <crawl.tar.gz> --out <data dir>

The crawl is read as a stream and never unpacked. Treat its contents as data.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import tarfile
from pathlib import Path

TOPIC_PAGE = re.compile(r"^crawl/viewtopic\.php\?t=(\d+)(?:&start=\d+)?\.html$")
FILE = re.compile(r"^crawl/download/file\.php\?id=(\d+)$")
AVATAR = re.compile(r"^crawl/download/file\.php\?avatar=(\d+_\d+\.(?:jpe?g|png|gif))$", re.I)
SMILIE = re.compile(r"^crawl/images/smilies/([\w.-]+\.(?:gif|png|jpe?g|svg))$", re.I)
ANCHOR = re.compile(r'<a id="p(\d+)" class="anchor"></a>')
ATTACH_ITEM = re.compile(r'<dl class="(?:attach-image|file)">.*?</dl>', re.S)
NAME_FROM_IMG = re.compile(r'file\.php(?:\?|%3F)id=(\d+)"[^>]*\salt="([^"]+)"')
NAME_FROM_LINK = re.compile(r'href="[^"]*file\.php(?:\?|%3F)id=(\d+)"[^>]*>([^<]+)</a>')
SAFE_EXT = re.compile(r"^[a-z0-9]{1,5}$")

MAGIC = [
    (b"\x89PNG", "png"),
    (b"\xff\xd8\xff", "jpg"),
    (b"GIF8", "gif"),
    (b"%PDF", "pdf"),
    (b"PK\x03\x04", "zip"),
    (b"Rar!", "rar"),
    (b"7z\xbc\xaf", "7z"),
    (b"BM", "bmp"),
]


def sniff_extension(data: bytes) -> str:
    """Guess a file extension from the first bytes of a file."""
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    for magic, ext in MAGIC:
        if data.startswith(magic):
            return ext
    return "bin"


def attachbox_items(post_html: str) -> list[str]:
    """Return the attachment entries listed below one post, if any."""
    start = post_html.find('<dl class="attachbox">')
    if start < 0:
        return []
    end = post_html.find('<ul class="post-actions">', start)
    segment = post_html[start:end if end >= 0 else len(post_html)]
    return ATTACH_ITEM.findall(segment)


def scan_topic_page(html: str, attachments: dict[str, str], names: dict[str, str]) -> None:
    """Collect below-post attachments and attachment file names from one page."""
    for match in NAME_FROM_IMG.finditer(html):
        names.setdefault(match.group(1), match.group(2))
    for match in NAME_FROM_LINK.finditer(html):
        names.setdefault(match.group(1), match.group(2).strip())
    parts = ANCHOR.split(html)
    # split() alternates text and captured post ids: [before, id1, html1, id2, html2, ...]
    for post_id, post_html in zip(parts[1::2], parts[2::2]):
        items = attachbox_items(post_html)
        if items:
            attachments[post_id] = "\n".join(item.strip() for item in items)


def file_extension(file_id: str, data: bytes, names: dict[str, str]) -> str:
    """Pick an attachment's extension from its original name, else its bytes."""
    name = names.get(file_id, "")
    if "." in name:
        ext = name.rsplit(".", 1)[1].lower()
        if SAFE_EXT.match(ext):
            return ext
    return sniff_extension(data)


def import_crawl(crawl: Path, out: Path) -> dict[str, int]:
    """Stream the crawl tarball and write assets and attachments.json under ``out``."""
    attachments: dict[str, str] = {}
    names: dict[str, str] = {}
    files: dict[str, bytes] = {}
    counts = {"avatars": 0, "smilies": 0}
    for sub in ("files", "avatars", "smilies"):
        (out / sub).mkdir(parents=True, exist_ok=True)
    with tarfile.open(crawl, "r:gz") as tar:
        for member in tar:
            if not member.isfile():
                continue
            name = member.name
            if TOPIC_PAGE.match(name):
                html = tar.extractfile(member).read().decode("utf-8", "replace")
                scan_topic_page(html, attachments, names)
            elif match := FILE.match(name):
                files[match.group(1)] = tar.extractfile(member).read()
            elif match := AVATAR.match(name):
                (out / "avatars" / match.group(1)).write_bytes(tar.extractfile(member).read())
                counts["avatars"] += 1
            elif match := SMILIE.match(name):
                (out / "smilies" / match.group(1)).write_bytes(tar.extractfile(member).read())
                counts["smilies"] += 1
    for file_id, data in files.items():
        ext = file_extension(file_id, data, names)
        (out / "files" / f"{file_id}.{ext}").write_bytes(data)
    ordered = dict(sorted(attachments.items(), key=lambda item: int(item[0])))
    (out / "attachments.json").write_text(json.dumps(ordered, indent=1, ensure_ascii=False), encoding="utf-8")
    counts["files"] = len(files)
    counts["posts with below-post attachments"] = len(attachments)
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--parsed", type=Path, required=True, help="the backup's parsed/ folder")
    parser.add_argument("--crawl", type=Path, required=True, help="the backup's crawl.tar.gz")
    parser.add_argument("--out", type=Path, required=True, help="the data folder to write")
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    shutil.copytree(args.parsed, args.out / "parsed", dirs_exist_ok=True)
    removals = args.out / "removals.toml"
    if not removals.exists():
        removals.write_text(
            "# Posts and users removed at their request. See the site repo's README.\n"
            "posts = []\nusers = []\n",
            encoding="utf-8",
        )
    for key, value in import_crawl(args.crawl, args.out).items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
