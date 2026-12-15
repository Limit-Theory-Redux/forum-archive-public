// Runs on 404.html. GitHub Pages ignores query strings when it looks for a file,
// so every old phpBB link (viewtopic.php?p=…, viewforum.php?f=…, memberlist.php?u=…)
// lands here; this sends it to the archive page that holds the same content.
(function () {
  "use strict";

  var POSTS_PER_PAGE = 15;
  var TOPICS_PER_PAGE = 25;
  var SHARD = 1000;
  var base = document.documentElement.dataset.base || "/";
  var params = new URLSearchParams(location.search);
  var script = location.pathname.toLowerCase().replace(/\/+$/, "").split("/").pop();

  function number(key) {
    var match = /^\d+/.exec(params.get(key) || "");
    return match ? parseInt(match[0], 10) : null;
  }

  function pagePath(kind, id, page) {
    return base + kind + "/" + id + "/" + (page > 1 ? page + "/" : "");
  }

  function go(target) {
    try {
      sessionStorage.setItem("ltfa-old-link", script + location.search + location.hash);
    } catch (error) {
      // Storage can be blocked; the redirect still works.
    }
    location.replace(target);
  }

  function notFound() {
    var block = document.getElementById("not-found");
    if (block) {
      block.hidden = false;
    } else {
      document.addEventListener("DOMContentLoaded", notFound);
    }
  }

  function topicLink() {
    var topic = number("t");
    if (topic === null) {
      return null;
    }
    var page = Math.floor((number("start") || 0) / POSTS_PER_PAGE) + 1;
    var anchor = /^#p\d+$/.test(location.hash) ? location.hash : "";
    return pagePath("t", topic, page) + anchor;
  }

  if (script === "viewtopic.php") {
    var post = number("p");
    if (post === null) {
      var direct = topicLink();
      return direct ? go(direct) : notFound();
    }
    fetch(base + "post-index/" + Math.floor(post / SHARD) + ".json")
      .then(function (response) { return response.ok ? response.json() : {}; })
      .then(function (index) {
        var hit = index[String(post)];
        if (hit) {
          return go(pagePath("t", hit[0], hit[1]) + "#p" + post);
        }
        var fallback = topicLink();
        return fallback ? go(fallback) : notFound();
      })
      .catch(notFound);
    return;
  }
  if (script === "viewforum.php" && number("f") !== null) {
    return go(pagePath("f", number("f"), Math.floor((number("start") || 0) / TOPICS_PER_PAGE) + 1));
  }
  if (script === "memberlist.php" && number("u") !== null) {
    return go(base + "u/" + number("u") + "/");
  }
  if (script === "index.php") {
    return go(base);
  }
  notFound();
})();
