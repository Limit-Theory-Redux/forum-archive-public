// Copy-link buttons on posts, and the banner shown after an old forum link redirects here.
(function () {
  "use strict";

  document.addEventListener("click", function (event) {
    var button = event.target.closest(".copy-link");
    if (!button) {
      return;
    }
    var link = location.origin + location.pathname + "#" + button.dataset.anchor;
    navigator.clipboard.writeText(link).then(function () {
      var label = button.textContent;
      button.textContent = "Copied";
      setTimeout(function () { button.textContent = label; }, 1500);
    });
  });

  var banner = document.getElementById("old-link");
  var oldLink = null;
  try {
    oldLink = sessionStorage.getItem("ltfa-old-link");
    sessionStorage.removeItem("ltfa-old-link");
  } catch (error) {
    // Storage can be blocked; the banner is only a courtesy.
  }
  if (banner && oldLink) {
    document.getElementById("old-link-url").textContent = oldLink;
    banner.hidden = false;
    document.getElementById("old-link-dismiss").addEventListener("click", function () {
      banner.hidden = true;
    });
  }
})();
