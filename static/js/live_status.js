// "Connection lost" bar for the live screens (markup in base.html, #cmqLiveLost).
//
// The queue board, doctor console, My queue and TV board reload parts of the page
// with HTMX every 5-10 seconds. If a reload fails (server error, no network, or no
// answer within 10 seconds, see the htmx-config meta tag in base.html), HTMX keeps
// the old content on screen, which looks live but isn't. This bar says so, with the
// time of the last good update, and goes away by itself on the next good reload.
(function () {
  var bar = document.getElementById("cmqLiveLost");
  if (!bar) {
    return;
  }
  var since = document.getElementById("cmqLiveLostSince");
  var lastGood = new Date();

  function clock(date) {
    return date.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  }

  function lost() {
    since.textContent = "Last update " + clock(lastGood) + ".";
    bar.hidden = false;
  }

  function ok() {
    lastGood = new Date();
    bar.hidden = true;
  }

  document.body.addEventListener("htmx:afterRequest", function (event) {
    if (event.detail.successful) {
      ok();
    } else {
      lost();  // the server answered with an error (4xx/5xx)
    }
  });
  document.body.addEventListener("htmx:sendError", lost);  // no network
  document.body.addEventListener("htmx:timeout", lost);    // no answer within 10 s
  window.addEventListener("offline", function () {
    if (document.querySelector("[hx-trigger]")) {
      lost();
    }
  });
})();
