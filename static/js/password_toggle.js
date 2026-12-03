// Eye button on every password box to show or hide what was typed.
// Phone browsers have no built-in one (only Edge on Windows does, and style.css hides that
// one so there aren't two). The box goes back to hidden when the form is sent.
(function () {
  var EYE = '<i class="bi bi-eye" aria-hidden="true"></i>';
  var EYE_SLASH = '<i class="bi bi-eye-slash" aria-hidden="true"></i>';

  document.querySelectorAll('input[type="password"]').forEach(function (input) {
    var wrap = document.createElement("div");
    wrap.className = "cmq-password";
    input.parentNode.insertBefore(wrap, input);
    wrap.appendChild(input);

    var button = document.createElement("button");
    button.type = "button";
    button.className = "cmq-password-toggle";
    button.innerHTML = EYE;
    button.setAttribute("aria-label", "Show password");
    button.setAttribute("aria-pressed", "false");
    wrap.appendChild(button);

    function show(visible) {
      input.type = visible ? "text" : "password";
      button.innerHTML = visible ? EYE_SLASH : EYE;
      button.setAttribute("aria-label", visible ? "Hide password" : "Show password");
      button.setAttribute("aria-pressed", String(visible));
    }

    button.addEventListener("click", function () {
      show(input.type === "password");
      input.focus();
    });
    if (input.form) {
      input.form.addEventListener("submit", function () { show(false); });
    }
  });
})();
