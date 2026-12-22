/* BreatheIQ frontend utilities: abortable cached autocomplete & duplicate-submit protection */
(function () {
  "use strict";

  const geoCache = new Map();
  const MAX_CLIENT_CACHE = 40;

  function cacheSet(key, value) {
    if (geoCache.size >= MAX_CLIENT_CACHE) {
      const oldestKey = geoCache.keys().next().value;
      geoCache.delete(oldestKey);
    }
    geoCache.set(key, value);
  }

  function initAutocomplete(inputEl) {
    const form = inputEl.closest("form");
    if (!form) return;

    const latField = form.querySelector('input[name="lat"]');
    const lonField = form.querySelector('input[name="lon"]');
    const stateField = form.querySelector('input[name="state"]');
    const listId = inputEl.id ? inputEl.id + "-results" : "biq-geo-results";

    const listEl = document.createElement("ul");
    listEl.id = listId;
    listEl.className = "biq-autocomplete-list d-none";
    listEl.setAttribute("role", "listbox");
    inputEl.setAttribute("role", "combobox");
    inputEl.setAttribute("aria-autocomplete", "list");
    inputEl.setAttribute("aria-expanded", "false");
    inputEl.setAttribute("aria-controls", listId);

    const wrap = inputEl.closest(".biq-autocomplete-wrap") || inputEl.parentElement;
    wrap.appendChild(listEl);

    let timer = null;
    let activeAbort = null;
    let items = [];
    let activeIdx = -1;

    function closeList() {
      listEl.classList.add("d-none");
      listEl.innerHTML = "";
      items = [];
      activeIdx = -1;
      inputEl.setAttribute("aria-expanded", "false");
    }

    function selectItem(item) {
      inputEl.value = item.name;
      if (latField) latField.value = item.latitude;
      if (lonField) lonField.value = item.longitude;
      if (stateField) stateField.value = item.state || "";
      closeList();
    }

    function renderItems(results) {
      items = results || [];
      activeIdx = -1;
      listEl.innerHTML = "";
      if (!items.length) {
        closeList();
        return;
      }
      const frag = document.createDocumentFragment();
      items.forEach((item) => {
        const li = document.createElement("li");
        li.className = "biq-autocomplete-item";
        li.setAttribute("role", "option");
        li.setAttribute("aria-selected", "false");
        li.innerHTML =
          "<span><strong>" + escapeHtml(item.name) + "</strong>" +
          (item.state ? ", " + escapeHtml(item.state) : "") +
          "</span>" +
          "<small class=\"text-secondary\">" + escapeHtml(item.country_code || item.country || "") + "</small>";
        li.addEventListener("mousedown", function (ev) {
          ev.preventDefault();
          selectItem(item);
        });
        frag.appendChild(li);
      });
      listEl.appendChild(frag);
      listEl.classList.remove("d-none");
      inputEl.setAttribute("aria-expanded", "true");
    }

    inputEl.addEventListener("input", function () {
      if (latField) latField.value = "";
      if (lonField) lonField.value = "";
      if (stateField) stateField.value = "";
      const q = inputEl.value.trim();
      clearTimeout(timer);
      if (activeAbort) {
        activeAbort.abort();
        activeAbort = null;
      }
      if (q.length < 2) {
        closeList();
        return;
      }
      const qKey = q.toLowerCase();
      if (geoCache.has(qKey)) {
        renderItems(geoCache.get(qKey));
        return;
      }
      timer = setTimeout(function () {
        activeAbort = new AbortController();
        const signal = activeAbort.signal;
        fetch("/api/geocode/?q=" + encodeURIComponent(q), {
          headers: { Accept: "application/json" },
          signal: signal,
        })
          .then((resp) => (resp.ok ? resp.json() : { results: [] }))
          .then((data) => {
            const results = data.results || [];
            cacheSet(qKey, results);
            if (inputEl.value.trim().toLowerCase() === qKey) {
              renderItems(results);
            }
          })
          .catch((err) => {
            if (!err || err.name !== "AbortError") closeList();
          });
      }, 220);
    });

    inputEl.addEventListener("keydown", function (ev) {
      if (listEl.classList.contains("d-none") || !items.length) return;
      const nodes = listEl.querySelectorAll(".biq-autocomplete-item");
      if (ev.key === "ArrowDown") {
        ev.preventDefault();
        activeIdx = (activeIdx + 1) % items.length;
      } else if (ev.key === "ArrowUp") {
        ev.preventDefault();
        activeIdx = (activeIdx - 1 + items.length) % items.length;
      } else if (ev.key === "Enter" && activeIdx >= 0) {
        ev.preventDefault();
        selectItem(items[activeIdx]);
        return;
      } else if (ev.key === "Escape") {
        closeList();
        return;
      } else {
        return;
      }
      nodes.forEach((n, i) => n.setAttribute("aria-selected", i === activeIdx ? "true" : "false"));
    });

    document.addEventListener("click", function (ev) {
      if (!wrap.contains(ev.target)) closeList();
    });
  }

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("[data-city-autocomplete]").forEach(initAutocomplete);

    document.querySelectorAll("form[data-show-loading]").forEach(function (form) {
      form.addEventListener("submit", function (ev) {
        if (form.dataset.submitting === "1") {
          ev.preventDefault();
          return;
        }
        form.dataset.submitting = "1";
        const indicator = form.querySelector(".biq-loading-banner");
        if (indicator) indicator.classList.add("active");
        const submitBtn = form.querySelector('button[type="submit"]');
        if (submitBtn) submitBtn.setAttribute("aria-busy", "true");
        window.setTimeout(function () {
          delete form.dataset.submitting;
        }, 4000);
      });
    });
  });

  window.addEventListener("pageshow", function () {
    document.querySelectorAll("form[data-show-loading]").forEach(function (form) {
      delete form.dataset.submitting;
      const indicator = form.querySelector(".biq-loading-banner");
      if (indicator) indicator.classList.remove("active");
      const submitBtn = form.querySelector('button[type="submit"]');
      if (submitBtn) submitBtn.removeAttribute("aria-busy");
    });
  });
})();
