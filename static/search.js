// The search page. Runs Pagefind's search API and shows the results as a
// compact list: one row per topic, or one line per matching post, for 50
// matching pages per screen, or 200 when only one member's posts count. The
// query, filters, sort, view and screen are kept in the address, so a search
// can be linked.
(function () {
  "use strict";

  var PER_SCREEN = 50;
  // Most pages a member posted on match only in other members' posts, so a
  // screen of their own posts takes more pages to fill.
  var PER_AUTHOR_SCREEN = 200;
  var FORUMS_SHOWN = 6;
  var POSTS_SHOWN = 10;
  // The hidden heading each post starts with, "#17 by Name · 14 Jan 2014."
  var HEADING = /^#\d+(?: by [^<]*?)? · \d{2} \w{3} \d{4}\.\s*/;
  var base = document.documentElement.dataset.base || "/";
  var byId = function (id) { return document.getElementById(id); };
  var els = {
    form: byId("search-form"),
    q: byId("search-q"),
    layout: byId("search"),
    forums: byId("forum-list"),
    forumMore: byId("forum-more"),
    years: byId("year-list"),
    authorBox: byId("author-filter"),
    author: byId("author"),
    authorNames: byId("author-names"),
    filtersBox: byId("filters-box"),
    filtersOn: byId("filters-on"),
    count: byId("results-count"),
    range: byId("results-range"),
    sort: byId("sort"),
    views: document.querySelectorAll("[data-view]"),
    results: byId("results"),
    pager: byId("result-pages")
  };
  var pagefind = null;
  var allFilters = {};
  var lastCounts = {};
  var showAllForums = false;
  var run = 0;
  var typing = null;
  var narrow = window.matchMedia("(max-width: 640px)");
  var state = readState();

  function readState() {
    var params = new URLSearchParams(location.search);
    return {
      q: params.get("q") || "",
      forums: params.getAll("forum"),
      years: params.getAll("year"),
      author: params.get("author") || "",
      sort: params.get("sort") || "",
      view: params.get("view") === "posts" ? "posts" : "topics",
      page: Math.max(1, parseInt(params.get("page"), 10) || 1)
    };
  }

  function stateUrl(changes) {
    var next = Object.assign({}, state, changes);
    var params = new URLSearchParams();
    if (next.q) { params.set("q", next.q); }
    next.forums.forEach(function (forum) { params.append("forum", forum); });
    next.years.forEach(function (year) { params.append("year", year); });
    if (next.author) { params.set("author", next.author); }
    if (next.sort) { params.set("sort", next.sort); }
    if (next.view !== "topics") { params.set("view", next.view); }
    if (next.page > 1) { params.set("page", String(next.page)); }
    var query = params.toString();
    return location.pathname + (query ? "?" + query : "");
  }

  function update(changes, remember) {
    var url = stateUrl(changes);
    Object.assign(state, changes);
    if (url !== location.pathname + location.search) {
      history[remember ? "pushState" : "replaceState"](null, "", url);
    }
    search();
  }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) { node.className = className; }
    if (text !== undefined) { node.textContent = text; }
    return node;
  }

  // Pagefind gives titles HTML-escaped ("R&amp;D"); this returns the text.
  function unescapeHtml(html) {
    var box = document.createElement("textarea");
    box.innerHTML = html || "";
    return box.value;
  }

  function plural(count, noun) {
    return count.toLocaleString("en") + " " + noun + (count === 1 ? "" : "s");
  }

  // "page 2", "pages 1–3" or "pages 1, 3–4".
  function pageLabel(pages) {
    var sorted = Array.from(new Set(pages)).sort(function (a, b) { return a - b; });
    var runs = [];
    sorted.forEach(function (page) {
      var last = runs[runs.length - 1];
      if (last && page === last[1] + 1) { last[1] = page; } else { runs.push([page, page]); }
    });
    var text = runs.map(function (r) { return r[0] === r[1] ? String(r[0]) : r[0] + "–" + r[1]; }).join(", ");
    return (sorted.length === 1 ? "page " : "pages ") + text;
  }

  function yearLabel(years) {
    var sorted = Array.from(years).sort();
    if (!sorted.length) { return ""; }
    return sorted[0] === sorted[sorted.length - 1] ? sorted[0] : sorted[0] + "–" + sorted[sorted.length - 1];
  }

  // A post's heading reads "#17 by Name · 14 Jan 2014", or "#17 · 14 Jan 2014"
  // for a removed post.
  function postParts(title) {
    var text = unescapeHtml(title);
    var match = /^#(\d+)(?: by (.*?))?(?: · ([^·]*))?$/.exec(text);
    if (!match) { return { number: 0, name: "", who: text }; }
    var name = match[2] || "";
    return { number: parseInt(match[1], 10), name: name, who: [name, match[3]].filter(Boolean).join(" · ") };
  }

  // The author filter picks pages the member posted on. With words to
  // match as well, only that member's own posts count as matches.
  function onlyAuthor() {
    return Boolean(state.author && state.q.trim());
  }

  function perScreen() {
    return onlyAuthor() ? PER_AUTHOR_SCREEN : PER_SCREEN;
  }

  function postsOf(page) {
    return (page.sub_results || [])
      .filter(function (sub) { return sub.url.indexOf("#p") !== -1; })
      .map(function (sub) {
        var parts = postParts(sub.title);
        var hits = (sub.locations || []).length;
        return { url: sub.url, number: parts.number, name: parts.name, who: parts.who, excerpt: sub.excerpt, hits: hits };
      })
      .filter(function (post) { return !onlyAuthor() || post.name === state.author; });
  }

  function topicTitle(page) {
    return unescapeHtml(page.meta.title).replace(/ \(page \d+\)$/, "");
  }

  function groupByTopic(pages) {
    var topics = new Map();
    pages.forEach(function (page) {
      var posts = postsOf(page);
      if (onlyAuthor() && !posts.length) { return; }
      var match = /\/t\/(\d+)\/(?:(\d+)\/)?/.exec(page.url);
      var key = match ? match[1] : page.url;
      var topic = topics.get(key);
      if (!topic) {
        topic = {
          url: page.url, title: topicTitle(page), forum: (page.filters.forum || [])[0] || "",
          excerpt: page.excerpt, pages: [], years: new Set(), posts: []
        };
        topics.set(key, topic);
      }
      topic.pages.push(match && match[2] ? parseInt(match[2], 10) : 1);
      (page.filters.year || []).forEach(function (year) { topic.years.add(year); });
      topic.posts = topic.posts.concat(posts);
    });
    topics.forEach(function (topic) {
      topic.posts.sort(function (a, b) { return a.number - b.number; });
      // The snippet comes from the post with the most matches: a page's own
      // excerpt starts with the topic title and the hidden post heading.
      var best = topic.posts.reduce(function (top, post) { return !top || post.hits > top.hits ? post : top; }, null);
      if (best) { topic.excerpt = best.excerpt; }
    });
    return Array.from(topics.values());
  }

  // Pagefind's excerpts are escaped text with <mark> around the matches. A
  // page's excerpt can start with its title, then the hidden post heading.
  function excerptHtml(html, title) {
    var text = html || "";
    var heading = title ? el("span", "", title + ". ").innerHTML : "";
    if (heading && text.indexOf(heading) === 0) { text = text.slice(heading.length); }
    return text.replace(HEADING, "");
  }

  function snippet(html, title) {
    var node = el("div", "result-snippet");
    node.innerHTML = excerptHtml(html, title);
    return node;
  }

  function matchLine(post) {
    var item = el("li");
    var link = el("a", "match-num", post.number ? "#" + post.number : "Post");
    link.href = post.url;
    var text = el("span", "match-text");
    text.innerHTML = excerptHtml(post.excerpt);
    item.append(link, el("span", "match-who", post.who), text);
    return item;
  }

  function matchList(posts) {
    var list = el("ol", "match-posts");
    posts.slice(0, POSTS_SHOWN).forEach(function (post) { list.append(matchLine(post)); });
    if (posts.length > POSTS_SHOWN) {
      var more = el("li", "match-more");
      var button = el("button", "link-button", "Show " + (posts.length - POSTS_SHOWN) + " more");
      button.type = "button";
      button.addEventListener("click", function () {
        posts.slice(POSTS_SHOWN).forEach(function (post) { list.insertBefore(matchLine(post), more); });
        more.remove();
      });
      more.append(button);
      list.append(more);
    }
    return list;
  }

  function topicRow(topic) {
    var row = el("div", "result");
    var line = el("div", "result-line");
    var title = el("a", "result-title", topic.title);
    title.href = topic.url;
    var meta = el("span", "result-meta");
    meta.append(el("span", "", [topic.forum, yearLabel(topic.years)].filter(Boolean).join(" · ")));
    line.append(title, el("span", "result-pages", pageLabel(topic.pages)), meta);
    row.append(line, snippet(topic.excerpt, topic.title));
    if (topic.posts.length) {
      var toggle = el("button", "result-toggle", plural(topic.posts.length, "post") + " ▸");
      toggle.type = "button";
      toggle.setAttribute("aria-expanded", "false");
      var list = null;
      toggle.addEventListener("click", function () {
        var open = toggle.getAttribute("aria-expanded") !== "true";
        if (open && !list) {
          list = matchList(topic.posts);
          row.append(list);
        }
        list.hidden = !open;
        toggle.setAttribute("aria-expanded", String(open));
        toggle.textContent = plural(topic.posts.length, "post") + (open ? " ▾" : " ▸");
      });
      meta.append(toggle);
    }
    return row;
  }

  function postRows(pages) {
    var rows = [];
    pages.forEach(function (page) {
      var posts = postsOf(page);
      var context = { topic: topicTitle(page), forum: (page.filters.forum || [])[0] || "", topicUrl: page.url };
      if (!posts.length && !onlyAuthor()) {
        posts = [{ url: page.url, number: 0, who: "", excerpt: page.excerpt }];
      }
      posts.forEach(function (post) { rows.push(Object.assign({}, post, context)); });
    });
    return rows;
  }

  function postRow(post) {
    var row = el("div", "result");
    var line = el("div", "result-line");
    var number = el("a", "match-num", post.number ? "#" + post.number : "Page");
    number.href = post.url;
    var topic = el("a", "result-topic", post.topic);
    topic.href = post.topicUrl;
    line.append(number, el("span", "match-who", post.who), topic, el("span", "result-meta", post.forum));
    row.append(line, snippet(post.excerpt, post.topic));
    return row;
  }

  function renderResults(pages, total, start) {
    els.results.textContent = "";
    if (!total) {
      els.count.textContent = "No matches";
      els.range.textContent = "";
      els.results.append(el("p", "no-results", "Try fewer or different words, or clear the filters."));
      return;
    }
    var end = start + pages.length;
    els.count.textContent = plural(total, state.q.trim() ? "matching page" : "page");
    var list = el("div", "result-list");
    var range = "Results " + (start + 1) + "–" + end;
    var by = onlyAuthor() ? " by " + state.author : "";
    if (state.view === "posts") {
      var rows = postRows(pages);
      els.range.textContent = range + ": " + plural(rows.length, "post") + by;
      rows.forEach(function (post) { list.append(postRow(post)); });
    } else {
      var topics = groupByTopic(pages);
      var posts = topics.reduce(function (sum, topic) { return sum + topic.posts.length; }, 0);
      els.range.textContent = range + (by ? ": " + plural(posts, "post") + by + " in " : ", in ") + plural(topics.length, "topic");
      topics.forEach(function (topic) { list.append(topicRow(topic)); });
    }
    if (!list.childElementCount) {
      els.results.append(el("p", "no-results", "None of their posts on these pages match. The next pages may have some."));
      return;
    }
    els.results.append(list);
  }

  function renderPager(screens) {
    els.pager.textContent = "";
    if (screens < 2) { return; }
    var current = Math.min(state.page, screens);
    var shown = [1, screens];
    for (var page = Math.max(1, current - 2); page <= Math.min(screens, current + 2); page++) { shown.push(page); }
    shown = Array.from(new Set(shown)).sort(function (a, b) { return a - b; });
    var previous = 0;
    function link(target, text, className) {
      var node = el("a", className, text);
      node.href = stateUrl({ page: target });
      node.addEventListener("click", function (event) {
        event.preventDefault();
        update({ page: target }, true);
        els.layout.scrollIntoView({ block: "start" });
      });
      els.pager.append(node);
    }
    shown.forEach(function (page) {
      if (page - previous > 1) { els.pager.append(el("span", "gap", "…")); }
      if (page === current) {
        var here = el("span", "page current", String(page));
        here.setAttribute("aria-current", "page");
        els.pager.append(here);
      } else {
        link(page, String(page), "page");
      }
      previous = page;
    });
    if (current < screens) { link(current + 1, "Next", "page wide"); }
  }

  function renderFilters(counts) {
    lastCounts = counts;
    var forumCounts = counts.forum || {};
    var forums = Object.keys(allFilters.forum || {})
      .map(function (name) { return { name: name, count: forumCounts[name] || 0 }; })
      .filter(function (f) { return f.count > 0 || state.forums.indexOf(f.name) !== -1; })
      .sort(function (a, b) { return b.count - a.count || a.name.localeCompare(b.name); });
    var visible = showAllForums ? forums : forums.filter(function (f, i) {
      return i < FORUMS_SHOWN || state.forums.indexOf(f.name) !== -1;
    });
    els.forums.textContent = "";
    visible.forEach(function (forum) {
      var label = el("label", "filter-option");
      var box = el("input");
      box.type = "checkbox";
      box.checked = state.forums.indexOf(forum.name) !== -1;
      box.addEventListener("change", function () {
        var chosen = state.forums.filter(function (name) { return name !== forum.name; });
        if (box.checked) { chosen.push(forum.name); }
        update({ forums: chosen, page: 1 }, true);
      });
      label.append(box, el("span", "filter-name", forum.name), el("span", "filter-count", forum.count.toLocaleString("en")));
      els.forums.append(label);
    });
    els.forumMore.hidden = forums.length <= FORUMS_SHOWN;
    els.forumMore.textContent = showAllForums ? "Fewer forums" : "All " + forums.length + " forums";

    var yearCounts = counts.year || {};
    els.years.textContent = "";
    Object.keys(allFilters.year || {}).sort().forEach(function (year) {
      var on = state.years.indexOf(year) !== -1;
      var chip = el("button", "year-chip" + (!on && !yearCounts[year] ? " empty" : ""), year);
      chip.type = "button";
      chip.setAttribute("aria-pressed", String(on));
      chip.addEventListener("click", function () {
        var chosen = state.years.filter(function (y) { return y !== year; });
        if (!on) { chosen.push(year); }
        update({ years: chosen, page: 1 }, true);
      });
      els.years.append(chip);
    });
  }

  function renderEmpty() {
    els.count.textContent = "";
    els.range.textContent = "";
    els.results.textContent = "";
    els.pager.textContent = "";
    els.results.append(el("p", "no-results", "Type a word or two above, or pick a forum or year to browse."));
    renderFilters(allFilters);
  }

  function syncControls() {
    if (document.activeElement !== els.q) { els.q.value = state.q; }
    if (document.activeElement !== els.author) { els.author.value = state.author; }
    els.sort.value = state.sort;
    els.views.forEach(function (button) {
      button.setAttribute("aria-pressed", String(button.dataset.view === state.view));
    });
    var on = state.forums.length + state.years.length + (state.author ? 1 : 0);
    els.filtersOn.textContent = on ? "· " + on + " on" : "";
  }

  // On a phone the filters fold away behind their heading.
  function fitFilters() {
    els.filtersBox.open = !narrow.matches;
  }

  async function search() {
    var token = ++run;
    syncControls();
    var filters = {};
    if (state.forums.length) { filters.forum = { any: state.forums }; }
    if (state.years.length) { filters.year = { any: state.years }; }
    if (state.author) { filters.author = state.author; }
    var term = state.q.trim();
    if (!term && !Object.keys(filters).length) {
      renderEmpty();
      return;
    }
    var options = { filters: filters };
    if (state.sort) { options.sort = { date: state.sort === "new" ? "desc" : "asc" }; }
    if (!els.results.childElementCount) { els.count.textContent = "Searching…"; }
    els.results.setAttribute("aria-busy", "true");
    var response = await pagefind.search(term || null, options);
    if (token !== run) { return; }
    var total = response.results.length;
    var size = perScreen();
    var screens = Math.max(1, Math.ceil(total / size));
    var start = (Math.min(state.page, screens) - 1) * size;
    var pages = await Promise.all(response.results.slice(start, start + size).map(function (r) { return r.data(); }));
    if (token !== run) { return; }
    renderFilters(response.filters || {});
    renderResults(pages, total, start);
    renderPager(screens);
    els.results.removeAttribute("aria-busy");
  }

  function wireControls() {
    els.form.addEventListener("submit", function (event) {
      event.preventDefault();
      clearTimeout(typing);
      update({ q: els.q.value, page: 1 }, true);
    });
    els.q.addEventListener("input", function () {
      clearTimeout(typing);
      typing = setTimeout(function () { update({ q: els.q.value, page: 1 }, false); }, 300);
    });
    els.sort.addEventListener("change", function () { update({ sort: els.sort.value, page: 1 }, true); });
    els.views.forEach(function (button) {
      button.addEventListener("click", function () { update({ view: button.dataset.view }, true); });
    });
    els.forumMore.addEventListener("click", function () {
      showAllForums = !showAllForums;
      renderFilters(lastCounts);
    });
    els.author.addEventListener("change", function () {
      var typed = els.author.value.trim().toLowerCase();
      var name = Object.keys(allFilters.author || {}).find(function (n) { return n.toLowerCase() === typed; });
      update({ author: name || "", page: 1 }, true);
    });
    narrow.addEventListener("change", fitFilters);
    window.addEventListener("popstate", function () {
      state = readState();
      search();
    });
  }

  async function start() {
    wireControls();
    syncControls();
    fitFilters();
    try {
      pagefind = await import(base + "pagefind/pagefind.js");
      await pagefind.options({ excerptLength: 24 });
      allFilters = await pagefind.filters();
    } catch (error) {
      els.layout.hidden = false;
      els.results.append(el("p", "no-results", "Search couldn't load. You can still browse the forums from the front page."));
      return;
    }
    var authors = Object.keys(allFilters.author || {}).sort(function (a, b) { return a.localeCompare(b); });
    els.authorBox.hidden = authors.length === 0;
    authors.forEach(function (name) {
      var option = el("option");
      option.value = name;
      els.authorNames.append(option);
    });
    els.layout.hidden = false;
    search();
  }

  start();
})();
