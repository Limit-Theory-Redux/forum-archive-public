"""Load the archive's data folder into plain objects for the site builder.

The data folder (the private data repo) holds:

- ``parsed/fora``, ``parsed/topics``, ``parsed/users``: the forum as JSON;
- ``files/``, ``avatars/``, ``smilies/``: attachments and images;
- ``attachments.json``: attachments listed below a post, by post id;
- ``removals.toml``: posts and users removed at their request;
- ``optin.toml``: members who asked to show their full name and avatar.
  Everyone else appears under a shortened name, without an avatar.
"""

from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

POSTS_PER_PAGE = 15
TOPICS_PER_PAGE = 25
REMOVED_NAME = "Removed user"
UNKNOWN_NAME = "Former member"


def shorten(name: str) -> str:
    """A member's name as its first two letters, *** and its last letter, for members who haven't opted in.

    Keeping the last letter makes far fewer members share a shortened name
    than the first letters alone. Names of three letters or fewer keep only
    their first letter.
    """
    return name[:1] + "***" if len(name) <= 3 else name[:2] + "***" + name[-1]


@dataclass
class User:
    """A forum member as shown next to their posts."""

    id: int
    name: str
    rank: str
    colour: str
    avatar: str
    joined: datetime | None
    removed: bool = False
    public: bool = False
    post_count: int = 0
    topics: list["Topic"] = field(default_factory=list)


@dataclass
class Post:
    """One post; ``number`` is its 1-based position in the topic."""

    id: int
    number: int
    time: datetime
    user_id: int | None
    message: str
    removed: bool = False

    @property
    def page(self) -> int:
        """The topic page this post appears on."""
        return (self.number - 1) // POSTS_PER_PAGE + 1


@dataclass
class Topic:
    """A topic with its posts in order."""

    id: int
    forum_id: int
    title: str
    posts: list[Post]

    @property
    def first(self) -> Post:
        return self.posts[0]

    @property
    def last(self) -> Post:
        return self.posts[-1]

    @property
    def page_count(self) -> int:
        return (len(self.posts) - 1) // POSTS_PER_PAGE + 1

    def page_posts(self, page: int) -> list[Post]:
        start = (page - 1) * POSTS_PER_PAGE
        return self.posts[start:start + POSTS_PER_PAGE]


@dataclass
class Forum:
    """A forum or category; categories have children but no topics."""

    id: int
    parent_id: int | None
    name: str
    child_ids: list[int]
    topics: list[Topic] = field(default_factory=list)

    @property
    def post_count(self) -> int:
        return sum(len(topic.posts) for topic in self.topics)

    @property
    def last_time(self) -> datetime | None:
        return max((topic.last.time for topic in self.topics), default=None)

    @property
    def page_count(self) -> int:
        return max(1, (len(self.topics) - 1) // TOPICS_PER_PAGE + 1)

    def page_topics(self, page: int) -> list[Topic]:
        start = (page - 1) * TOPICS_PER_PAGE
        return self.topics[start:start + TOPICS_PER_PAGE]


@dataclass
class Archive:
    """Everything the site builder renders."""

    forums: dict[int, Forum]
    topics: dict[int, Topic]
    users: dict[int, User]
    posts: dict[int, tuple[Topic, Post]]
    below_post_attachments: dict[int, str]
    files: dict[int, str]
    avatars: set[str]
    smilies: set[str]
    removed_user_names: set[str]
    shortened_names: dict[str, str]
    data_dir: Path

    def user_for(self, post: Post) -> User:
        """The post's author, or a stand-in for guests and deleted members."""
        user = self.users.get(post.user_id) if post.user_id is not None else None
        return user or User(id=0, name=UNKNOWN_NAME, rank="", colour="", avatar="", joined=None)

    def categories(self) -> list[Forum]:
        """Top-level forums (categories), in the board's order."""
        roots = [forum for forum in self.forums.values() if forum.parent_id is None]
        return sorted(roots, key=lambda forum: forum.id)

    def children(self, forum: Forum) -> list[Forum]:
        return [self.forums[child] for child in forum.child_ids if child in self.forums]

    def trail(self, forum: Forum) -> list[Forum]:
        """The forum's ancestors, outermost first, ending with the forum itself."""
        chain = [forum]
        while chain[0].parent_id is not None and chain[0].parent_id in self.forums:
            chain.insert(0, self.forums[chain[0].parent_id])
        return chain


def _time(value: int | None) -> datetime | None:
    return datetime.fromtimestamp(value, timezone.utc) if value else None


def _read_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def _read_toml(path: Path) -> dict:
    if not path.exists():
        return {}
    with path.open("rb") as handle:
        return tomllib.load(handle)


def _load_users(data_dir: Path, removed_users: set[int], public_users: set[int]
                ) -> tuple[dict[int, User], set[str], dict[str, str]]:
    """The members, the names of removed members, and real names mapped to shortened ones."""
    users: dict[int, User] = {}
    removed_names: set[str] = set()
    shortened: dict[str, str] = {}
    for path in (data_dir / "parsed" / "users").glob("*.json"):
        raw = _read_json(path)
        user_id = int(raw["userId"])
        real_name = raw.get("name") or ""
        removed = user_id in removed_users
        public = not removed and user_id in public_users
        if removed:
            name = REMOVED_NAME
            removed_names.add(real_name)
        elif public or not real_name:
            name = real_name or UNKNOWN_NAME
        else:
            name = shorten(real_name)
            shortened[real_name] = name
        avatar = (raw.get("avatar") or "").rsplit("avatar=", 1)[-1] if raw.get("avatar") else ""
        users[user_id] = User(
            id=user_id,
            name=name,
            rank="" if removed else raw.get("rank") or "",
            colour="" if removed else raw.get("usernameColour") or "",
            avatar=avatar if public else "",
            joined=None if removed else _time(raw.get("registrationTime")),
            removed=removed,
            public=public,
        )
    removed_names.discard("")
    return users, removed_names, shortened


def _load_topic(raw: dict, removed_posts: set[int], removed_users: set[int]) -> Topic | None:
    posts = []
    for number, item in sorted(raw.get("posts", {}).items(), key=lambda pair: int(pair[0])):
        user_id = item.get("userId")
        post_id = int(item["postId"])
        posts.append(Post(
            id=post_id,
            number=int(number),
            time=_time(item.get("time")),
            user_id=int(user_id) if user_id is not None else None,
            message=item.get("message") or "",
            removed=post_id in removed_posts or (user_id is not None and int(user_id) in removed_users),
        ))
    if not posts or raw.get("forumId") is None:
        return None
    title = raw.get("title") or posts[0].message[:60] or f"Topic {raw['topicId']}"
    return Topic(id=int(raw["topicId"]), forum_id=int(raw["forumId"]), title=title, posts=posts)


def load(data_dir: Path, topic_limit: int = 0) -> Archive:
    """Load the data folder. ``topic_limit`` keeps only that many topics, for quick test builds."""
    removals = _read_toml(data_dir / "removals.toml")
    removed_posts = {int(i) for i in removals.get("posts", [])}
    removed_users = {int(i) for i in removals.get("users", [])}
    public_users = {int(i) for i in _read_toml(data_dir / "optin.toml").get("users", [])}
    users, removed_names, shortened_names = _load_users(data_dir, removed_users, public_users)
    forums: dict[int, Forum] = {}
    for path in (data_dir / "parsed" / "fora").glob("*.json"):
        raw = _read_json(path)
        forums[int(raw["forumId"])] = Forum(
            id=int(raw["forumId"]),
            parent_id=raw.get("parentForumId"),
            name=raw["name"],
            child_ids=[int(child) for child in raw.get("childFora") or []],
        )
    topics: dict[int, Topic] = {}
    paths = sorted((data_dir / "parsed" / "topics").glob("*.json"), key=lambda p: int(p.stem))
    for path in paths[:topic_limit] if topic_limit else paths:
        topic = _load_topic(_read_json(path), removed_posts, removed_users)
        if topic and topic.forum_id in forums:
            topics[topic.id] = topic
    posts: dict[int, tuple[Topic, Post]] = {}
    for topic in topics.values():
        forums[topic.forum_id].topics.append(topic)
        for post in topic.posts:
            posts[post.id] = (topic, post)
            if post.user_id in users:
                users[post.user_id].post_count += 1
        if topic.first.user_id in users:
            users[topic.first.user_id].topics.append(topic)
    for forum in forums.values():
        forum.topics.sort(key=lambda topic: topic.last.time, reverse=True)
    for user in users.values():
        user.topics.sort(key=lambda topic: topic.first.time)

    attachments_path = data_dir / "attachments.json"
    below = _read_json(attachments_path) if attachments_path.exists() else {}
    files = {}
    for path in (data_dir / "files").glob("*.*"):
        if path.stem.isdigit():
            files[int(path.stem)] = path.name
    return Archive(
        forums=forums,
        topics=topics,
        users=users,
        posts=posts,
        below_post_attachments={int(key): value for key, value in below.items()},
        files=files,
        avatars={p.name for p in (data_dir / "avatars").glob("*")} if (data_dir / "avatars").exists() else set(),
        smilies={p.name for p in (data_dir / "smilies").glob("*")} if (data_dir / "smilies").exists() else set(),
        removed_user_names=removed_names,
        shortened_names=shortened_names,
        data_dir=data_dir,
    )
