const params = new URLSearchParams(window.location.search);
const SEV = { CRITICAL: "#ff3b5c", HIGH: "#ff8a1f", MEDIUM: "#ffd23f", LOW: "#3aa7ff", SAFE: "#2dffa8" };
const RING_C = 2 * Math.PI * 52;

function safeDecode(s) {
  try { return decodeURIComponent(s); } catch (e) { return s; }
}
function esc(s) {
  return String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

const rawScore = params.get("score");
const level = (params.get("level") || "CRITICAL").toUpperCase();
const score = Math.max(0, Math.min(100, Number((rawScore && rawScore !== "scanning") ? rawScore : 85) || 85));
const targetUrl = safeDecode(params.get("url") || "");
const sev = SEV[level] || SEV.CRITICAL;

// ---------- header / incident meta ----------
document.documentElement.style.setProperty('--sev', sev);
document.getElementById("level").textContent = level;
document.getElementById("blocked-url").textContent = targetUrl || "Unknown URL";
document.getElementById("incident-id").textContent =
  "SNX-" + Math.random().toString(16).slice(2, 8).toUpperCase();
document.getElementById("incident-ts").textContent =
  new Date().toISOString().replace("T", " ").slice(0, 19) + " UTC";

// ---------- animated score + gauge ----------
(function animateScore() {
  const el = document.getElementById("score");
  const ring = document.getElementById("ring-fg");
  requestAnimationFrame(() => requestAnimationFrame(() => {
    ring.style.strokeDashoffset = RING_C * (1 - score / 100);
  }));
  const start = performance.now();
  const dur = 1100;
  (function tick(now) {
    const t = Math.min(1, (now - start) / dur);
    const eased = 1 - Math.pow(1 - t, 3);
    el.textContent = Math.round(score * eased);
    if (t < 1) requestAnimationFrame(tick);
  })(start);
})();

// ---------- report guidance ----------
// The extension cannot file a report itself, so it sends the user to the official portal.
function reportAttack() {
  window.open("https://cybercrime.gov.in/", "_blank", "noopener,noreferrer");
}

function proceed() {
  if (!confirm("This link is dangerous. Are you absolutely sure?")) return;
  let dest;
  try { dest = new URL(targetUrl); } catch (e) { return; }
  if (dest.protocol === "http:" || dest.protocol === "https:") {
    window.location.href = dest.href;
  }
}

document.getElementById("report-btn").addEventListener("click", reportAttack);
document.getElementById("proceed-btn").addEventListener("click", proceed);
