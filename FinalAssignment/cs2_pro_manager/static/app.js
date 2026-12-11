/* Small progressive enhancements. The site works without JavaScript. */
document.documentElement.classList.add("js");

// Mobile menu
document.addEventListener("click", function (e) {
  var toggle = e.target.closest(".nav-toggle");
  if (!toggle) return;
  var open = document.documentElement.classList.toggle("nav-open");
  toggle.setAttribute("aria-expanded", open ? "true" : "false");
});

// Show progress on slow actions (API sync, scraping, reports) and stop double submits
document.addEventListener("submit", function (e) {
  var form = e.target;
  var btn = form.querySelector("button.primary, button.btn:not([type=button])");
  if (!btn || form.dataset.noBusy !== undefined) return;
  btn.dataset.html = btn.innerHTML;
  btn.textContent = form.dataset.busy || "Working...";
  btn.classList.add("is-busy");
  window.setTimeout(function () { btn.disabled = true; }, 0);
});
window.addEventListener("pageshow", function () {
  document.querySelectorAll("button.is-busy").forEach(function (b) {
    b.disabled = false; b.classList.remove("is-busy"); if (b.dataset.html) b.innerHTML = b.dataset.html;
  });
});

// Filter a table as you type: <input data-filter="#id">
document.addEventListener("input", function (e) {
  var input = e.target.closest("[data-filter]");
  if (!input) return;
  var needle = input.value.trim().toLowerCase();
  document.querySelectorAll(input.dataset.filter + " tbody tr").forEach(function (row) {
    row.hidden = needle && row.textContent.toLowerCase().indexOf(needle) === -1;
  });
});

// Copy a block of text: <button data-copy="#id">
document.addEventListener("click", function (e) {
  var btn = e.target.closest("[data-copy]");
  if (!btn || !navigator.clipboard) return;
  var target = document.querySelector(btn.dataset.copy);
  if (!target) return;
  navigator.clipboard.writeText(target.innerText.trim()).then(function () {
    var old = btn.textContent; btn.textContent = "Copied";
    window.setTimeout(function () { btn.textContent = old; }, 1600);
  });
});
