// Small progressive enhancements. Every form still works without JavaScript.

// Reading progress bar (the marigold line at the top).
(() => {
  const bar = document.querySelector(".progress span");
  if (!bar) return;
  const update = () => {
    const max = document.documentElement.scrollHeight - innerHeight;
    bar.style.width = max > 0 ? `${Math.min(100, (scrollY / max) * 100)}%` : "0";
  };
  addEventListener("scroll", update, { passive: true });
  addEventListener("resize", update);
  update();
})();

// "Refresh brief": a live run takes a while, so say what's happening.
document.querySelectorAll("form[data-run]").forEach((form) => {
  form.addEventListener("submit", () => {
    const button = form.querySelector("button");
    const status = form.querySelector(".run-status");
    button.disabled = true;
    button.textContent = "Building your brief…";
    if (status) status.textContent = "Collecting, summarizing and fact-checking. This can take a minute.";
  });
});

// More / Less: save without reloading. Clicking the active button again clears the vote.
document.querySelectorAll("form[data-vote]").forEach((form) => {
  form.addEventListener("click", async (event) => {
    const button = event.target.closest("button");
    if (!button) return;
    event.preventDefault();
    const wasPressed = button.getAttribute("aria-pressed") === "true";
    const body = new FormData(form);
    body.set("value", wasPressed ? "0" : button.value);
    try {
      const res = await fetch(form.action, { method: "POST", body, headers: { Accept: "application/json" } });
      if (!res.ok) throw new Error(res.statusText);
      const { value } = await res.json();
      form.querySelectorAll("button").forEach((b) =>
        b.setAttribute("aria-pressed", String(Number(b.value) === value && value !== 0)));
    } catch {
      form.requestSubmit(button); // fall back to a normal form post
    }
  });
});
