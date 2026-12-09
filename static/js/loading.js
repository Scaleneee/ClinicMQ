// Full-screen "Loading..." cover while the next page loads (markup in base.html, #cmqLoading).
//
// It starts when a form is sent or a link to another page is clicked. From that moment
// the whole screen is locked: clicks, taps and a second submit are all ignored, so a
// button pressed twice can't save the same thing twice. The cover itself only fades in
// after 150 ms, so fast pages don't flash. The new page replaces it when it arrives.
//
// Skipped for: links that open a new tab, downloads, #anchors, Bootstrap toggles,
// HTMX live refreshes, and anything marked data-no-loading.
(function () {
  var cover = document.getElementById("cmqLoading");
  if (!cover) {
    return;
  }
  var text = document.getElementById("cmqLoadingText");
  var busy = false;
  var timers = [];

  function show(label) {
    busy = true;
    text.textContent = label;
    cover.classList.add("is-active");
    cover.setAttribute("aria-hidden", "false");
    document.body.setAttribute("aria-busy", "true");
    if (document.activeElement && document.activeElement.blur) {
      document.activeElement.blur();  // so Enter or Space can't press the button again
    }
    timers.push(setTimeout(function () { cover.classList.add("is-visible"); }, 150));
    timers.push(setTimeout(function () { cover.classList.add("is-slow"); }, 10000));
  }

  function hide() {
    busy = false;
    timers.forEach(clearTimeout);
    timers = [];
    cover.classList.remove("is-active", "is-visible", "is-slow");
    cover.setAttribute("aria-hidden", "true");
    document.body.removeAttribute("aria-busy");
  }

  // While loading, swallow every click and tap, and Enter/Space (which press buttons).
  // Other keys still work, so F5 can reload a page that never finishes.
  document.addEventListener("click", function (event) {
    if (busy) {
      event.preventDefault();
      event.stopPropagation();
    }
  }, true);
  document.addEventListener("keydown", function (event) {
    if (busy && (event.key === "Enter" || event.key === " ")) {
      event.preventDefault();
      event.stopPropagation();
    }
  }, true);

  // Forms. Bubble phase, so confirm.js (capture phase) has already decided:
  // if it stopped the submit to ask "Are you sure?", defaultPrevented is true and we wait.
  document.addEventListener("submit", function (event) {
    if (busy) {
      event.preventDefault();  // second submit while the first is still loading
      return;
    }
    var form = event.target;
    if (event.defaultPrevented || form.hasAttribute("data-no-loading") ||
        (form.target && form.target !== "_self") ||
        form.hasAttribute("hx-post") || form.hasAttribute("hx-get")) {
      return;
    }
    var method = (event.submitter && event.submitter.getAttribute("formmethod")) || form.method || "get";
    show(method.toLowerCase() === "post" ? "Please wait…" : "Loading…");
  });

  // Links to another page.
  document.addEventListener("click", function (event) {
    if (event.defaultPrevented || event.button !== 0 ||
        event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
      return;
    }
    var link = event.target.closest && event.target.closest("a[href]");
    if (!link || link.hasAttribute("download") || link.hasAttribute("data-no-loading") ||
        link.hasAttribute("data-bs-toggle") || (link.target && link.target !== "_self")) {
      return;
    }
    var raw = link.getAttribute("href");
    if (!raw || raw.charAt(0) === "#" || /^(javascript|mailto|tel):/i.test(raw)) {
      return;
    }
    var url = new URL(link.href, window.location.href);
    if (url.origin !== window.location.origin || url.searchParams.has("download")) {
      return;
    }
    if (url.pathname === window.location.pathname && url.search === window.location.search && url.hash) {
      return;  // jump to a spot on this same page
    }
    show("Loading…");
  });

  // Coming back with the browser's Back button can restore this page from cache,
  // cover and all: take it away again.
  window.addEventListener("pageshow", hide);
})();
