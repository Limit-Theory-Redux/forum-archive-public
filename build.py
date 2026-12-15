"""Build the Limit Theory forum archive site from the data folder.

Usage::

    python build.py --data <data folder> [--out site] [--site-url https://…] [--base-path /] [--topics N]

Settings default to ``site.toml``; command-line options override them.
After the build, run Pagefind on the output folder to add search::

    npx pagefind --site site
"""

from __future__ import annotations

import argparse
import time
import tomllib
from pathlib import Path
from urllib.parse import urlsplit

from archive.data import load
from archive.site import ROOT, SiteBuilder, SiteConfig


def read_config(args: argparse.Namespace) -> SiteConfig:
    with (ROOT / "site.toml").open("rb") as handle:
        settings = tomllib.load(handle)
    base_path = args.base_path if args.base_path is not None else settings.get("base_path", "/")
    if not base_path.startswith("/"):
        # Git Bash turns a /path argument into C:/Program Files/Git/path; set MSYS_NO_PATHCONV=1.
        raise SystemExit(f"base path must start with /, got {base_path!r}")
    if not base_path.endswith("/"):
        base_path += "/"
    site_url = args.site_url if args.site_url is not None else settings.get("site_url", "")
    if site_url and urlsplit(site_url).path.strip("/"):
        raise SystemExit(f"site URL must be an origin without a path (put the path in base path), got {site_url!r}")
    return SiteConfig(
        title=settings.get("title", "Limit Theory Forums"),
        site_url=site_url,
        base_path=base_path,
        removal_contact=settings.get("removal_contact", ""),
        unlisted_forums=frozenset(int(i) for i in settings.get("unlisted_forums", [])),
        most_discussed_forums=frozenset(int(i) for i in settings.get("most_discussed_forums", [])),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--data", type=Path, required=True, help="the data folder (the private data repo)")
    parser.add_argument("--out", type=Path, default=ROOT / "site", help="where to write the site")
    parser.add_argument("--site-url", help="the public origin, e.g. https://forums.ltredux.org")
    parser.add_argument("--base-path", help="the path the site is served under, e.g. / or /forum-archive-public/")
    parser.add_argument("--topics", type=int, default=0, help="build only this many topics, for a quick test")
    args = parser.parse_args()

    started = time.perf_counter()
    archive = load(args.data, topic_limit=args.topics)
    builder = SiteBuilder(archive, read_config(args), args.out)
    builder.build()
    print(f"{len(archive.topics)} topics, {len(archive.posts)} posts, {builder.written} pages "
          f"({len(builder.pages)} listed) in {time.perf_counter() - started:.0f}s -> {args.out}")


if __name__ == "__main__":
    main()
