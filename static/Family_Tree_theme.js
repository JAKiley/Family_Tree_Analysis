// Light/dark toggle shared by the report and the upload form.
// Load this in <head> (not deferred) so the saved choice applies before the page paints.
(function () {
  var root = document.documentElement;
  var KEY = "familyTreeTheme";

  function saved() {
    try { return localStorage.getItem(KEY); } catch (e) { return null; }
  }

  function current() {
    var choice = root.getAttribute("data-theme");
    if (choice) return choice;
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }

  function label(button) {
    var dark = current() === "dark";
    button.textContent = dark ? "☀️ Light mode" : "🌙 Dark mode";
    button.setAttribute("aria-pressed", dark ? "true" : "false");
  }

  var choice = saved();
  if (choice === "light" || choice === "dark") root.setAttribute("data-theme", choice);

  document.addEventListener("DOMContentLoaded", function () {
    var button = document.createElement("button");
    button.type = "button";
    button.className = "theme-toggle";
    label(button);
    button.addEventListener("click", function () {
      var next = current() === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", next);
      try { localStorage.setItem(KEY, next); } catch (e) { /* private window: just don't remember */ }
      label(button);
    });
    document.body.appendChild(button);
  });
})();
