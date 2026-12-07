// Shared, purely informational overlay - never a "confirm to continue" gate. The user's own
// click on the ATS's real Submit button is what already gates everything; this banner only
// makes it easy to see what the fill engine did before that click happens.
window.JAB = window.JAB || {};

const BANNER_ID = "jab-review-banner";

window.JAB.showBanner = function showBanner({ filled = [], skippedEeo = [], unmapped = [] }) {
  document.getElementById(BANNER_ID)?.remove();

  const banner = document.createElement("div");
  banner.id = BANNER_ID;
  Object.assign(banner.style, {
    position: "fixed", bottom: "16px", right: "16px", zIndex: 2147483647,
    width: "320px", maxHeight: "70vh", overflowY: "auto",
    background: "#ffffff", color: "#1a1a1a", border: "1px solid #d0d0d0",
    borderRadius: "10px", boxShadow: "0 4px 24px rgba(0,0,0,0.25)",
    font: "13px/1.4 -apple-system, Segoe UI, Arial, sans-serif", padding: "14px",
  });

  const title = document.createElement("div");
  title.textContent = "ShortList Autofill - review before you submit";
  title.style.cssText = "font-weight:700;margin-bottom:8px;";
  banner.appendChild(title);

  const section = (label, items, color) => {
    if (!items.length) return;
    const h = document.createElement("div");
    h.textContent = `${label} (${items.length})`;
    h.style.cssText = `font-weight:600;color:${color};margin-top:8px;`;
    banner.appendChild(h);
    const ul = document.createElement("ul");
    ul.style.cssText = "margin:4px 0 0;padding-left:18px;";
    for (const item of items) {
      const li = document.createElement("li");
      li.textContent = item;
      ul.appendChild(li);
    }
    banner.appendChild(ul);
  };

  section("Filled", filled, "#1a7f37");
  section("Skipped - looked like an EEO/demographic question, answer it yourself", skippedEeo, "#9a6700");
  section("Could not confidently map - check these manually", unmapped, "#cf222e");

  const note = document.createElement("div");
  note.textContent = "This extension never clicks Submit. Review everything above, then submit the form yourself.";
  note.style.cssText = "margin-top:10px;font-style:italic;color:#57606a;";
  banner.appendChild(note);

  const close = document.createElement("button");
  close.textContent = "Dismiss";
  close.style.cssText = "margin-top:10px;padding:4px 10px;border:1px solid #d0d0d0;border-radius:6px;background:#f6f8fa;cursor:pointer;";
  close.onclick = () => banner.remove();
  banner.appendChild(close);

  document.body.appendChild(banner);
};
