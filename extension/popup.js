const statusEl = document.getElementById("status");
const fillBtn = document.getElementById("fillBtn");
const prepareBtn = document.getElementById("prepareBtn");
const markAppliedSection = document.getElementById("markAppliedSection");
const markAppliedBtn = document.getElementById("markAppliedBtn");

let currentTab = null;
let currentApplyData = null;

async function refresh() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  currentTab = tab;
  const data = await chrome.runtime.sendMessage({ type: "GET_APPLY_DATA", url: tab.url });
  currentApplyData = data;

  fillBtn.hidden = true;
  prepareBtn.hidden = true;
  markAppliedSection.hidden = true;

  if ((!data || data.error) && !(data && data.match)) {
    // Not "no job matches" - the dashboard didn't answer (not running, or an error page).
    statusEl.className = "not-approved";
    statusEl.textContent = "Can't reach the ShortList dashboard. Start it (Start Review Dashboard.bat or ./start.sh) and reopen this popup.";
    return;
  }
  if (!data.match) {
    statusEl.className = "no-match";
    statusEl.textContent = "No approved ShortList job matches this page. Approve the job in the dashboard first.";
    return;
  }

  statusEl.className = "match";
  statusEl.textContent = `Matches: ${data.company} - ${data.title} (approved)`;

  if (!data.has_resume || !data.has_cover_letter) {
    prepareBtn.hidden = false;
  }
  fillBtn.hidden = false;
  // Nothing here can see whether the user actually clicked Submit on the real page below -
  // this is the manual bridge, always offered once a job matches, regardless of whether this
  // popup was the one that filled it.
  markAppliedSection.hidden = false;
}

fillBtn.addEventListener("click", async () => {
  if (!currentTab) return;
  fillBtn.disabled = true;
  fillBtn.textContent = "Filling…";
  try {
    await chrome.tabs.sendMessage(currentTab.id, { type: "TRIGGER_FILL" });
    window.close();
  } catch (err) {
    statusEl.textContent = String(err).includes("Receiving end does not exist")
      ? "Reload this page, then click Fill again - the page was opened before the extension was ready."
      : `Could not fill this page: ${err}`;
    fillBtn.disabled = false;
    fillBtn.textContent = "Fill this page";
  }
});

prepareBtn.addEventListener("click", async () => {
  if (!currentApplyData || !currentApplyData.job_id) return;
  prepareBtn.disabled = true;
  prepareBtn.textContent = "Preparing…";
  const result = await chrome.runtime.sendMessage({ type: "PREPARE_APPLY", jobId: currentApplyData.job_id });
  prepareBtn.disabled = false;
  prepareBtn.textContent = "Prepare application files";
  if (!result || result.ok !== true) {
    statusEl.textContent = `Could not prepare files: ${result?.error || "unknown error"}`;
    return;
  }
  await refresh();
});

markAppliedBtn.addEventListener("click", async () => {
  if (!currentApplyData || !currentApplyData.job_id) return;
  if (!confirm(`Mark ${currentApplyData.company} - ${currentApplyData.title} as applied? This logs it to your tracker and removes it from Approved. Only confirm if you actually submitted the application.`)) return;
  markAppliedBtn.disabled = true;
  markAppliedBtn.textContent = "Marking…";
  const result = await chrome.runtime.sendMessage({ type: "MARK_APPLIED", jobId: currentApplyData.job_id });
  if (!result || result.ok !== true) {
    markAppliedBtn.disabled = false;
    markAppliedBtn.textContent = "Mark as applied";
    statusEl.textContent = `Could not mark as applied: ${result?.error || "unknown error"}`;
    return;
  }
  statusEl.className = "match";
  statusEl.textContent = `Marked as applied. Logged to your Applied log.`;
  fillBtn.hidden = true;
  prepareBtn.hidden = true;
  markAppliedSection.hidden = true;
});

refresh();
