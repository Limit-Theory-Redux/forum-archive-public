"""Rewrite post HTML from the old forum for the archive site.

Posts keep phpBB's markup. This module points links at the archive's own
pages, attachments and smilies at the archive's copies, drops anything that
runs script, blanks quotes of users removed at their request, and shows
quoted members under the same shortened name as their own posts.
"""

from __future__ import annotations

import html
import re
from typing import Callable
from urllib.parse import parse_qs, urlsplit

from .colours import readable
from .data import POSTS_PER_PAGE, TOPICS_PER_PAGE, Archive

FORUM_HOST = re.compile(r"^(?:https?:)?//(?:www\.)?forums\.ltheory\.com(?=/|$)", re.I)
FORUM_SCRIPT = re.compile(r"^(?:\./|/)?(viewtopic|viewforum|memberlist|index|download/file)\.php", re.I)
ATTRIBUTE = re.compile(r'\s(href|src)="([^"]*)"')
SCRIPT_BLOCK = re.compile(r"<script\b.*?</script\s*>", re.I | re.S)
EVENT_ATTRIBUTE = re.compile(r"""\son[a-z]+\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)""", re.I)
DATA_SRC = re.compile(r'\sdata-src="[^"]*"')
UPLOAD_ICON = re.compile(r'<img src="images/upload_icons/[^"]*"[^>]*>\s*')
IMG_TAG = re.compile(r"<img\b(?![^>]*\sloading=)", re.I)
QUOTE_OPEN = re.compile(r"<blockquote\b[^>]*>", re.I)
QUOTE_TAG = re.compile(r"<(/?)blockquote\b[^>]*>", re.I)
CITE = re.compile(r"\s*(?:<div>)?\s*<cite>(.*?)\s+wrote:", re.I | re.S)
CITE_NAME = re.compile(r"(<cite>)((?:(?!</cite>).)*?)(\s+wrote:)", re.I | re.S)
TEXT_NODE = re.compile(r"(^|>)([^<]+)")
LEADING_INT = re.compile(r"^\d+")
STYLE = re.compile(r'\sstyle="[^"]*"')
TEXT_COLOUR = re.compile(r"(?<![-\w])(color:\s*)(#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b)")
REMOVED_QUOTE = '<blockquote class="removed-quote"><div>Quote of a removed post.</div></blockquote>'


def _int(values: dict[str, list[str]], key: str) -> int | None:
    """The leading digits of a query value; the scraper glued '.html' and worse onto some."""
    raw = values.get(key, [""])[0]
    match = LEADING_INT.match(raw)
    return int(match.group()) if match else None


def _readable_style(match: re.Match[str]) -> str:
    """A style attribute with its text colour lightened to read on the dark page."""
    return TEXT_COLOUR.sub(lambda m: m.group(1) + (readable(m.group(2)) or m.group(2)), match.group(0))


class LinkMapper:
    """Map old forum URLs to archive URLs.

    ``url`` turns a site path such as ``t/12/`` into a link under the site's base path.
    """

    def __init__(self, archive: Archive, url: Callable[[str], str]) -> None:
        self.archive = archive
        self.url = url

    def topic_page(self, topic_id: int, page: int = 1) -> str:
        return self.url(f"t/{topic_id}/" if page <= 1 else f"t/{topic_id}/{page}/")

    def forum_page(self, forum_id: int, page: int = 1) -> str:
        return self.url(f"f/{forum_id}/" if page <= 1 else f"f/{forum_id}/{page}/")

    def user_page(self, user_id: int) -> str:
        return self.url(f"u/{user_id}/")

    def post_link(self, post_id: int) -> str | None:
        found = self.archive.posts.get(post_id)
        if not found:
            return None
        topic, post = found
        return f"{self.topic_page(topic.id, post.page)}#p{post.id}"

    def file_link(self, file_id: int) -> str | None:
        name = self.archive.files.get(file_id)
        return self.url(f"files/{name}") if name else None

    def map(self, raw: str) -> str | None:
        """The archive URL for an old forum link, or None to leave the link alone."""
        value = html.unescape(raw).replace("%3F", "?").replace("%3f", "?").strip()
        on_forum_host = bool(FORUM_HOST.match(value))
        value = FORUM_HOST.sub("", value)
        script = FORUM_SCRIPT.match(value)
        if not script:
            return self.url("") if on_forum_host and value in ("", "/") else None
        parts = urlsplit(value)
        query = parse_qs(parts.query.removesuffix(".html"))
        fragment = parts.fragment
        name = script.group(1).lower()
        if name == "viewtopic":
            post_id = _int(query, "p")
            if post_id is not None and (link := self.post_link(post_id)):
                return link
            topic_id = _int(query, "t")
            if topic_id in self.archive.topics:
                page = (_int(query, "start") or 0) // POSTS_PER_PAGE + 1
                anchor = f"#{fragment}" if re.fullmatch(r"p\d+", fragment) else ""
                return self.topic_page(topic_id, page) + anchor
            return None
        if name == "viewforum":
            forum_id = _int(query, "f")
            if forum_id in self.archive.forums:
                return self.forum_page(forum_id, (_int(query, "start") or 0) // TOPICS_PER_PAGE + 1)
            return None
        if name == "memberlist":
            user_id = _int(query, "u")
            user = self.archive.users.get(user_id)
            return self.user_page(user_id) if user and not user.removed else None
        if name == "download/file":
            file_id = _int(query, "id")
            return self.file_link(file_id) if file_id is not None else None
        return self.url("")


class MessageRewriter:
    """Rewrite one post's HTML for the archive."""

    def __init__(self, archive: Archive, links: LinkMapper) -> None:
        self.archive = archive
        self.links = links

    def _attribute(self, match: re.Match[str]) -> str:
        name, value = match.group(1), match.group(2)
        if value.strip().lower().startswith(("javascript:", "vbscript:", "data:text")):
            return f' {name}="#"'
        if name == "src" and value.startswith("images/smilies/"):
            smilie = value.rsplit("/", 1)[-1]
            if smilie in self.archive.smilies:
                return f' src="{self.links.url("smilies/" + smilie)}"'
        mapped = self.links.map(value)
        return f' {name}="{html.escape(mapped)}"' if mapped else match.group(0)

    def _blank_removed_quotes(self, text: str) -> str:
        """Replace quotes whose cite names a removed user, nested quotes included."""
        names = self.archive.removed_user_names
        if not names or "<blockquote" not in text.lower():
            return text
        out, position = [], 0
        for opening in QUOTE_OPEN.finditer(text):
            if opening.start() < position:
                continue
            cite = CITE.match(text, opening.end())
            if not cite or html.unescape(re.sub(r"<[^>]+>", "", cite.group(1))).strip() not in names:
                continue
            depth, end = 0, len(text)
            for tag in QUOTE_TAG.finditer(text, opening.start()):
                depth += -1 if tag.group(1) else 1
                if depth == 0:
                    end = tag.end()
                    break
            out.append(text[position:opening.start()])
            out.append(REMOVED_QUOTE)
            position = end
        out.append(text[position:])
        return "".join(out)

    def _shorten_cites(self, text: str) -> str:
        """Put a quoted member's shortened name in the quote's "X wrote:" line."""
        names = self.archive.shortened_names
        if not names or "<cite>" not in text.lower():
            return text

        def text_node(match: re.Match[str]) -> str:
            shown = names.get(html.unescape(match.group(2)).strip())
            return match.group(1) + html.escape(shown) if shown else match.group(0)

        return CITE_NAME.sub(lambda m: m.group(1) + TEXT_NODE.sub(text_node, m.group(2)) + m.group(3), text)

    def rewrite(self, message: str, post_id: int) -> str:
        """The post's HTML, ready to place in a page."""
        text = message
        if extra := self.archive.below_post_attachments.get(post_id):
            text += f'\n<div class="attachments"><div class="attachments-title">Attachments</div>{extra}</div>'
        text = SCRIPT_BLOCK.sub("", text)
        text = EVENT_ATTRIBUTE.sub("", text)
        text = DATA_SRC.sub("", text)
        text = UPLOAD_ICON.sub("", text)
        text = ATTRIBUTE.sub(self._attribute, text)
        text = STYLE.sub(_readable_style, text)
        text = IMG_TAG.sub('<img loading="lazy"', text)
        return self._shorten_cites(self._blank_removed_quotes(text))
