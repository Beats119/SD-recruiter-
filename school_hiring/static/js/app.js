/* Progressive enhancement only: every page works with this file absent.
   Three behaviours — copy, print, confirm — plus honest pending states. */
(() => {
  "use strict";

  const status = document.querySelector("[data-copy-status]");

  const copyText = async (text) => {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return;
    }
    const helper = document.createElement("textarea");
    helper.value = text;
    helper.setAttribute("readonly", "");
    helper.className = "honeypot";
    document.body.appendChild(helper);
    helper.select();
    const copied = document.execCommand("copy");
    helper.remove();
    if (!copied) throw new Error("Copy was not available");
  };

  document.querySelectorAll("[data-copy-target]").forEach((button) => {
    const original = button.innerHTML;
    button.addEventListener("click", async () => {
      const target = document.querySelector(button.dataset.copyTarget);
      if (!target) return;
      const text = "value" in target ? target.value : target.textContent;
      try {
        await copyText(text.trim());
        button.textContent = button.dataset.copiedLabel || "Copied";
        if (status) status.textContent = button.dataset.copiedLabel || "Copied";
      } catch (_error) {
        button.textContent = "Select and copy manually";
        if ("value" in target) {
          target.focus();
          target.select();
        }
      }
      window.setTimeout(() => { button.innerHTML = original; }, 2400);
    });
  });

  document.querySelectorAll("[data-print]").forEach((button) => {
    button.addEventListener("click", () => window.print());
  });

  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (!window.confirm(form.dataset.confirm)) event.preventDefault();
    });
  });

  /* On slow networks a submitted form must say so, and must not submit
     twice. The button is disabled only after the submit has begun. */
  document.querySelectorAll("form[data-pending]").forEach((form) => {
    form.addEventListener("submit", () => {
      const button = form.querySelector("[type='submit']");
      if (!button || button.disabled) return;
      button.disabled = true;
      button.textContent = form.dataset.pending;
    });
  });
})();
