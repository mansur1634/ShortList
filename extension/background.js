// Service worker - the ONLY place in this extension that talks to the local ShortList
// dashboard (127.0.0.1:5051). Content scripts run in the ATS page's origin and would be
// subject to that page's CORS/CSP if they tried to fetch a different origin themselves;
// a background service worker with a declared host_permissions entry for 127.0.0.1:5051 can
// fetch it regardless, which is why every backend call is relayed through here rather than
// done directly in a content script. Nothing here ever clicks anything on a page or knows
// what a "submit" button is - it only moves data between the dashboard and the content
// scripts that fill fields.

const BACKEND = "http://127.0.0.1:5051";

async function getApplyData(url) {
  const res = await fetch(`${BACKEND}/api/apply-data?url=${encodeURIComponent(url)}`);
  if (!res.ok) return { match: false, error: `Backend returned ${res.status}` };
  return res.json();
}

async function getFile(jobId, which) {
  const res = await fetch(`${BACKEND}/api/apply-data/file?job_id=${encodeURIComponent(jobId)}&which=${which}`);
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    return { ok: false, error: body.error || `Backend returned ${res.status}` };
  }
  const buf = await res.arrayBuffer();
  const bytes = new Uint8Array(buf);
  let binary = "";
  for (let i = 0; i < bytes.length; i++) binary += String.fromCharCode(bytes[i]);
  const base64 = btoa(binary);
  const disposition = res.headers.get("Content-Disposition") || "";
  // filename*=UTF-8''... (non-ASCII names) wins; a plain filename="..." comes quoted when the
  // name has spaces ("Jane Doe Resume.pdf") - keep the quotes out of the uploaded name.
  const star = disposition.match(/filename\*=UTF-8''([^;]+)/i);
  const plain = disposition.match(/filename="?([^";]+)"?/i);
  const filename = star ? decodeURIComponent(star[1].trim()) : plain ? plain[1].trim() : `${which}.docx`;
  const mimeType = res.headers.get("Content-Type") || "application/octet-stream";
  return { ok: true, base64, filename, mimeType };
}

async function prepareApply(jobId) {
  const res = await fetch(`${BACKEND}/api/queue/${encodeURIComponent(jobId)}/prepare-apply`, { method: "POST" });
  return res.json();
}

// Nothing in this extension can see the real Submit click on the ATS's own page - that
// happens entirely outside anything here, by design. This is the manual bridge: the popup
// calls it once the user tells us they actually submitted, which logs the job to the Excel
// tracker and removes it from the dashboard's Approved queue.
async function markApplied(jobId) {
  const res = await fetch(`${BACKEND}/api/queue/${encodeURIComponent(jobId)}/mark-applied`, { method: "POST" });
  return res.json();
}

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  (async () => {
    try {
      if (msg.type === "GET_APPLY_DATA") sendResponse(await getApplyData(msg.url));
      else if (msg.type === "GET_FILE") sendResponse(await getFile(msg.jobId, msg.which));
      else if (msg.type === "PREPARE_APPLY") sendResponse(await prepareApply(msg.jobId));
      else if (msg.type === "MARK_APPLIED") sendResponse(await markApplied(msg.jobId));
      else sendResponse({ ok: false, error: `Unknown message type: ${msg.type}` });
    } catch (err) {
      sendResponse({ ok: false, match: false, error: String(err) });
    }
  })();
  return true; // keep the message channel open for the async response
});
