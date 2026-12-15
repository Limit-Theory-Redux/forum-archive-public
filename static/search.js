// The search page: Pagefind's UI, started from ?q= and ?author= in the address.
(function () {
  "use strict";

  var base = document.documentElement.dataset.base || "/";
  var params = new URLSearchParams(location.search);
  var ui = new PagefindUI({
    element: "#search",
    bundlePath: base + "pagefind/",
    showSubResults: true,
    showImages: false,
    excerptLength: 30,
    translations: { placeholder: "Search posts and topics" }
  });
  var author = params.get("author");
  if (author) {
    ui.triggerFilters({ author: [author] });
  }
  var query = params.get("q");
  if (query) {
    ui.triggerSearch(query);
  }
})();
