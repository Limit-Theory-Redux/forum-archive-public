"""Render the archive to a folder of static pages."""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .colours import readable
from .content import LinkMapper, MessageRewriter
from .data import Archive, Forum, Post, Topic, User

ROOT = Path(__file__).resolve().parent.parent
MARKER = ".archive-site"
DEFAULT_NAME_COLOUR = "#b1e051"
POST_INDEX_SHARD = 1000


@dataclass
class SiteConfig:
    """Settings from site.toml and the command line."""

    title: str
    site_url: str
    base_path: str
    removal_contact: str
    unlisted_forums: frozenset[int] = field(default_factory=frozenset)
    most_discussed_forums: frozenset[int] = field(default_factory=frozenset)


def name_colour(colour: str) -> str:
    """The member's forum colour, lightened if needed to read on the page."""
    return readable(colour) or DEFAULT_NAME_COLOUR


def pager(current: int, total: int) -> list[int | None]:
    """Page numbers to show around the current page; None marks a gap."""
    shown = sorted({1, total, *range(max(1, current - 2), min(total, current + 2) + 1)})
    out: list[int | None] = []
    for page in shown:
        if out and page - out[-1] > 1:
            out.append(None)
        out.append(page)
    return out


def fmt_date(value: datetime | None) -> str:
    return value.strftime("%d %b %Y") if value else ""


def fmt_datetime(value: datetime | None) -> str:
    return value.strftime("%d %b %Y, %H:%M") if value else ""


class SiteBuilder:
    """Writes every page of the archive under ``out``."""

    def __init__(self, archive: Archive, config: SiteConfig, out: Path) -> None:
        self.archive = archive
        self.config = config
        self.out = out
        self.links = LinkMapper(archive, self.url)
        self.rewriter = MessageRewriter(archive, self.links)
        # Unlisted forums and their subforums: on the site, but not in any search.
        self.unlisted = self.with_subforums(config.unlisted_forums)
        self.env = Environment(
            loader=FileSystemLoader(ROOT / "templates"),
            autoescape=select_autoescape(["html", "xml"]),
            trim_blocks=True,
            lstrip_blocks=True,
        )
        self.env.filters.update(date=fmt_date, datetime=fmt_datetime, number=lambda n: f"{n:,}")
        self.env.globals.update(
            url=self.url,
            asset=self.asset,
            links=self.links,
            site=config,
            archive=archive,
            pager=pager,
            name_colour=name_colour,
            unlisted_ids=self.unlisted,
        )
        self.pages: list[str] = []  # the pages listed in the sitemap
        self.written = 0
        self.asset_urls: dict[str, str] = {}

    def with_subforums(self, forum_ids: frozenset[int]) -> set[int]:
        """The given forums and every forum below them."""
        return {
            forum.id for forum in self.archive.forums.values()
            if any(f.id in forum_ids for f in self.archive.trail(forum))
        }

    def url(self, path: str) -> str:
        """A link to a site path, under the configured base path."""
        return self.config.base_path + path

    def asset(self, path: str) -> str:
        """A link to a file in static/, with a hash of its contents, so a
        browser fetches it again after a change instead of using its cache."""
        if path not in self.asset_urls:
            digest = hashlib.sha256((ROOT / "static" / path).read_bytes()).hexdigest()[:10]
            self.asset_urls[path] = f"{self.url('static/' + path)}?v={digest}"
        return self.asset_urls[path]

    def absolute(self, path: str) -> str:
        return self.config.site_url.rstrip("/") + self.url(path) if self.config.site_url else ""

    def write(self, path: str, template: str, sitemap: bool = True, **context) -> None:
        """Render a template to ``path`` (a site path; folders get index.html)."""
        target = self.out / (path + "index.html" if path == "" or path.endswith("/") else path)
        target.parent.mkdir(parents=True, exist_ok=True)
        html = self.env.get_template(template).render(canonical=self.absolute(path), **context)
        target.write_text(html, encoding="utf-8")
        self.written += 1
        if sitemap:
            self.pages.append(path)

    def build(self) -> None:
        if self.out.exists():
            if not (self.out / MARKER).exists():
                raise SystemExit(f"{self.out} exists and was not made by this builder; not touching it.")
            shutil.rmtree(self.out)
        self.out.mkdir(parents=True)
        (self.out / MARKER).write_text("Built by forum-archive's build.py. Safe to delete.\n", encoding="utf-8")
        self.copy_assets()
        self.write("", "index.html", most_discussed=self.most_discussed())
        for forum in self.archive.forums.values():
            self.build_forum(forum)
        for topic in self.archive.topics.values():
            self.build_topic(topic)
        for user in self.archive.users.values():
            if not user.removed and user.post_count:
                self.write(f"u/{user.id}/", "user.html", user=user)
        self.write("search/", "search.html", sitemap=False)
        self.write("404.html", "404.html", sitemap=False)
        self.write_post_index()
        self.write_crawler_files()

    def copy_assets(self) -> None:
        shutil.copytree(ROOT / "static", self.out / "static")
        for folder in ("files", "smilies"):
            source = self.archive.data_dir / folder
            if source.exists():
                shutil.copytree(source, self.out / folder)
        # Only members who opted in have an avatar; nobody else's picture is published.
        shown = {user.avatar for user in self.archive.users.values() if user.avatar} & self.archive.avatars
        if shown:
            (self.out / "avatars").mkdir()
            for name in shown:
                shutil.copy2(self.archive.data_dir / "avatars" / name, self.out / "avatars" / name)

    def most_discussed(self, count: int = 5) -> list[Topic]:
        """The longest topics in the most-discussed forums (any listed forum if none are set)."""
        chosen = self.with_subforums(self.config.most_discussed_forums)
        topics = [
            topic for topic in self.archive.topics.values()
            if topic.forum_id not in self.unlisted and (not chosen or topic.forum_id in chosen)
        ]
        return sorted(topics, key=lambda topic: len(topic.posts), reverse=True)[:count]

    def build_forum(self, forum: Forum) -> None:
        trail = self.archive.trail(forum)
        children = self.archive.children(forum)
        unlisted = forum.id in self.unlisted
        for page in range(1, forum.page_count + 1):
            path = f"f/{forum.id}/" if page == 1 else f"f/{forum.id}/{page}/"
            self.write(path, "forum.html", sitemap=not unlisted, forum=forum, trail=trail, children=children,
                       page=page, topics=forum.page_topics(page), unlisted=unlisted)

    def post_view(self, post: Post) -> dict:
        """What the topic template needs for one post."""
        user: User = self.archive.user_for(post)
        removed = post.removed or user.removed
        return {
            "post": post,
            "user": user,
            "removed": removed,
            "html": "" if removed else self.rewriter.rewrite(post.message, post.id),
            "avatar": self.url(f"avatars/{user.avatar}") if user.avatar in self.archive.avatars else "",
        }

    def structured_data(self, topic: Topic, page: int, views: list[dict]) -> str:
        """schema.org DiscussionForumPosting for a topic page, as JSON-LD."""
        def person(user: User) -> dict:
            data = {"@type": "Person", "name": user.name}
            if user.id and not user.removed:
                data["url"] = self.absolute(f"u/{user.id}/") or self.url(f"u/{user.id}/")
            return data

        first_user = self.archive.user_for(topic.first)
        page_url = self.absolute(self.links.topic_page(topic.id, page)[len(self.config.base_path):])
        data = {
            "@context": "https://schema.org",
            "@type": "DiscussionForumPosting",
            "headline": topic.title,
            "url": page_url or self.links.topic_page(topic.id, page),
            "datePublished": topic.first.time.isoformat(),
            "author": person(first_user),
            "interactionStatistic": {
                "@type": "InteractionCounter",
                "interactionType": "https://schema.org/CommentAction",
                "userInteractionCount": len(topic.posts) - 1,
            },
            "comment": [
                {
                    "@type": "Comment",
                    "url": f"{page_url}#p{view['post'].id}" if page_url else f"#p{view['post'].id}",
                    "datePublished": view["post"].time.isoformat(),
                    "author": person(view["user"]),
                }
                for view in views if view["post"].number > 1 and not view["removed"]
            ],
        }
        return json.dumps(data, ensure_ascii=False).replace("</", "<\\/")

    def build_topic(self, topic: Topic) -> None:
        forum = self.archive.forums[topic.forum_id]
        trail = self.archive.trail(forum)
        unlisted = forum.id in self.unlisted
        for page in range(1, topic.page_count + 1):
            views = [self.post_view(post) for post in topic.page_posts(page)]
            path = f"t/{topic.id}/" if page == 1 else f"t/{topic.id}/{page}/"
            self.write(path, "topic.html", sitemap=not unlisted, topic=topic, forum=forum, trail=trail,
                       page=page, views=views, json_ld=self.structured_data(topic, page, views),
                       unlisted=unlisted)

    def write_post_index(self) -> None:
        """Shards mapping post id to [topic id, page], for old links handled in 404.html."""
        shards: dict[int, dict[str, list[int]]] = {}
        for post_id, (topic, post) in self.archive.posts.items():
            shards.setdefault(post_id // POST_INDEX_SHARD, {})[str(post_id)] = [topic.id, post.page]
        folder = self.out / "post-index"
        folder.mkdir()
        for shard, entries in shards.items():
            (folder / f"{shard}.json").write_text(json.dumps(entries, separators=(",", ":")), encoding="utf-8")

    def write_crawler_files(self) -> None:
        """robots.txt, llms.txt and, when the site URL is known, sitemap.xml."""
        robots = "User-agent: *\nAllow: /\n"
        if self.config.site_url:
            robots += f"\nSitemap: {self.absolute('sitemap.xml')}\n"
            self.write("sitemap.xml", "sitemap.xml", sitemap=False,
                       locations=[self.absolute(path) for path in self.pages])
        (self.out / "robots.txt").write_text(robots, encoding="utf-8")
        self.write("llms.txt", "llms.txt", sitemap=False, absolute=self.absolute,
                   total_posts=len(self.archive.posts))
