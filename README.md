# Limit Theory forum archive

A read-only, searchable archive of the old Limit Theory forums
(forums.ltheory.com, 2012–2020), built as a static site for GitHub Pages.

_To understand this, start by reading this file, then `build.py`,
`archive/data.py` and `templates/topic.html`._

## Two repos

- **This repo (public):** the site builder, page templates, styles and the
  deploy workflow. It holds no posts.
- **[forum-archive](https://github.com/Limit-Theory-Redux/forum-archive)
  (private):** the post data. Keeping it private means a post removed on
  request doesn't stay in public git history.

The deploy workflow checks out both, builds the site and publishes it to
Pages straight from the build, so no built pages are committed anywhere.

## Build locally

You need Python 3.11 or later and Node.js (for Pagefind).

```sh
pip install -r requirements.txt
python build.py --data ../forum-archive --out site
npx -y pagefind@1 --site site
python tools/serve.py --dir site --port 8000
```

Add `--topics 300` to `build.py` for a quick partial build. Search only
works after the Pagefind step. `tools/serve.py` serves `404.html` for
missing paths, as Pages does, so old links such as
`http://127.0.0.1:8000/viewtopic.php?p=54941` work locally too.

## What the build makes

- **Front page:** `/`, search first, then the forums.
- **Forums:** `/f/<forum id>/`, 25 topics per page (`/f/<id>/<n>/`),
  ordered by latest activity.
- **Topics:** `/t/<topic id>/`, 15 posts per page (`/t/<id>/<n>/`), the
  forum's own page size, so old `start=` offsets map one to one. Each post
  has the anchor `#p<post id>`.
- **Members:** `/u/<user id>/`.
- **Search:** `/search/?q=…`. `static/search.js` runs Pagefind's search
  API and lists 50 matching pages per screen: one row per topic, with the
  matching posts one line each under it, or one line per post. Filters for
  forum, year and author; sort by date. The author filter picks the pages a
  member posted on; with words to match as well, only their own posts are
  listed and counted, from 200 pages per screen, since most of those pages
  match only in other members' posts. The address keeps the query, filters,
  sort, view and screen (`forum=`, `year=`, `author=`, `sort=new` or `old`,
  `view=posts`, `page=`), so a search can be linked.
- **Static files:** the pages link `static/` files with a hash of their
  contents (`site.css?v=…`), so browsers fetch them again after a change.
- **`404.html`:** sends old phpBB links (`viewtopic.php?p=…&t=…&start=…`,
  `viewforum.php?f=…`, `memberlist.php?…u=…`) to the right page. It uses
  `post-index/<id / 1000>.json` to find a post's topic and page. GitHub
  Pages ignores query strings, so these all fall through to the 404 page.
  Never add a file named `viewtopic.php`.
- **Crawler files:** `robots.txt` and `llms.txt`, plus `sitemap.xml` when
  `site_url` is set. Topic pages carry schema.org `DiscussionForumPosting`
  data.

Links inside posts that point at the old forum are rewritten at build time
(`archive/content.py`). Attachments, avatars and smilies are served from the
archive's own copies.

## Removing a post or a member

Removal requests come in privately, never as a public issue. In the data
repo:

1. Add the post id to `posts`, or the member's id to `users`, in
   `removals.toml`, and commit.
   - A removed post shows as "removed at its author's request" and drops out
     of search.
   - A removed member's name becomes "Removed user", their posts are
     removed, and quotes of them in other posts are blanked.
2. Run this repo's Deploy workflow (Actions → Deploy → Run workflow). The
   live site updates in a few minutes.
3. Quotes of a single removed post aren't found automatically. Check the
   replies below it.

If someone asks for their posts to be erased from the data as well, delete
them from the JSON and rewrite the data repo's history with
`git filter-repo`.

## Names and profile pictures

Members appear under a shortened name, their first two letters, `***` and
their last letter (`Cornflakes_91` becomes `Co***1`; names of three letters
or fewer keep only their first letter), and without their profile picture. This applies to their posts, topic lists, member pages,
search results and the "Name wrote:" line of quotes. Names written in the
text of posts are left as they are.

Members who ask can have their full name and picture shown:

1. Check that the request comes from the member, e.g. from a Discord
   account the community knows as theirs.
2. Add their member id (from `/u/<id>/`) to `users` in the data repo's
   `optin.toml`, and commit.
3. Run this repo's Deploy workflow.

Only members on the list appear in the search page's author filter, because
shortened names aren't unique.

## Settings

Defaults are in `site.toml`; `build.py` options override them:

- `site_url`: the public origin, without a path, for canonical links and
  the sitemap, e.g. `https://limit-theory-redux.github.io`.
- `base_path`: `/` on a custom domain, `/forum-archive-public/` on
  `limit-theory-redux.github.io/forum-archive-public/`. Git Bash rewrites a
  `/path` argument into a Windows path, so set `MSYS_NO_PATHCONV=1` there.
- `removal_contact`: how to ask for a removal.
- `unlisted_forums`: forums kept on the site but left out of search engines
  (`noindex`), the sitemap, `llms.txt`, the site's search and the front
  page's most-discussed list. Subforums follow their parent. Off-Topic (9)
  is unlisted.
- `most_discussed_forums`: the forums the front page's most-discussed list
  draws from, with their subforums. It's set to the design forums, so forum
  games and role-play don't fill it.

## Importing the backup

`tools/import_backup.py` made the data repo from the 2020 backup's
`parsed/` JSON and `crawl.tar.gz`. It copied the JSON, the attachments,
avatars and smilies, and the attachments shown below posts, which the JSON
had dropped. It only needs to run again to rebuild the data repo from
scratch.
