// Shared fill engine, driven entirely by the field-map data each provider module registers.
// Its public surface is deliberately limited to: read fields, write field values, dispatch
// input/change events on what it wrote, populate file inputs, and render the review banner.
// There is no "final step" function beyond that, and no code anywhere in this engine (or in
// any provider module using it) locates or clicks a submit/apply-final button - that
// capability is simply absent, not gated. Mirrors the "stop before Submit" rule that today is
// only enforced by Claude choosing to follow SKILL.md/RUNBOOK.md's prose instructions - here
// it's enforced by the function that would do it not existing.
window.JAB = window.JAB || {};

function getPath(obj, path) {
  return path.split(".").reduce((o, k) => (o == null ? undefined : o[k]), obj);
}

// A field can use either `profilePath` (a single value) or `template` (a string like
// "{first_name} {last_name}" substituting one or more profile paths) - needed for providers
// like Lever whose form asks for one combined "Full name" field rather than separate
// first/last name fields the way profile.json stores them.
function resolveValue(profile, field) {
  if (field.template) {
    return field.template.replace(/\{([^}]+)\}/g, (_, path) => getPath(profile, path) ?? "").trim();
  }
  return getPath(profile, field.profilePath);
}

function dispatchChange(el) {
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.dispatchEvent(new Event("change", { bubbles: true }));
  el.dispatchEvent(new Event("blur", { bubbles: true }));
}

// SmartRecruiters' "Easy Apply" form (confirmed live 2026-09-09) renders every real field
// inside multiple levels of OPEN shadow DOM (web components) - a plain document.querySelector
// cannot see into a shadow root at all, so it would silently find nothing. This walks into
// every open shadow root it encounters (closed shadow roots, if a provider ever used one,
// are not accessible to a content script any more than to page JS - there is no workaround
// for that, and none of the providers built so far use one).
function deepQuerySelector(selector) {
  let found = null;
  const walk = (root) => {
    if (found) return;
    try {
      const direct = root.querySelector(selector);
      if (direct) { found = direct; return; }
    } catch {
      return;
    }
    const all = root.querySelectorAll("*");
    for (const el of all) {
      if (found) return;
      if (el.shadowRoot) walk(el.shadowRoot);
    }
  };
  walk(document);
  return found;
}

function deepQuerySelectorAll(selector) {
  const results = [];
  const walk = (root) => {
    try {
      results.push(...root.querySelectorAll(selector));
    } catch {
      // ignore invalid selector at this root
    }
    for (const el of root.querySelectorAll("*")) {
      if (el.shadowRoot) walk(el.shadowRoot);
    }
  };
  walk(document);
  return results;
}

function resolveElement(selector) {
  if (!selector) return null;
  try {
    const direct = document.querySelector(selector);
    if (direct) return direct;
  } catch {
    return null;
  }
  return deepQuerySelector(selector);
}

// Exposed for provider modules that need to locate a field outside the normal fieldMap flow
// (e.g. a file input whose id isn't stable enough to hardcode) - same shadow-DOM-piercing
// behavior as every other lookup in this file.
window.JAB.deepQuerySelector = deepQuerySelector;
window.JAB.deepQuerySelectorAll = deepQuerySelectorAll;

// Some providers (confirmed on Greenhouse's per-posting "custom questions" - work
// authorization, sponsorship, LinkedIn URL, etc.) generate a random field id per job posting,
// so a fixed CSS selector can't target them across different companies/postings. This finds
// the field by matching its visible label text instead, which stays stable even though the id
// underneath doesn't.
function resolveByLabelText(patterns) {
  const labels = deepQuerySelectorAll("label");
  for (const pattern of patterns) {
    const re = new RegExp(pattern, "i");
    // Real label text is often padded with newlines/indentation from the surrounding markup
    // (confirmed on SmartRecruiters: a "City" label's textContent was ~120 characters of
    // whitespace around the word) - collapse that before testing, so an anchored pattern like
    // "^city$" still matches instead of only ever matching an unanchored substring pattern.
    const label = labels.find((l) => re.test(l.textContent.replace(/\s+/g, " ").trim()));
    if (!label) continue;
    const forId = label.getAttribute("for");
    if (forId) {
      const el = label.getRootNode().getElementById
        ? label.getRootNode().getElementById(forId)
        : document.getElementById(forId);
      if (el) return el;
    }
    const nested = label.querySelector("input, select, textarea");
    if (nested) return nested;
  }
  return null;
}

function resolveField(field) {
  if (field.selector) {
    const el = resolveElement(field.selector);
    if (el) return el;
  }
  if (field.labelMatch) return resolveByLabelText(field.labelMatch);
  return null;
}

// Some design systems wrap a real native <input>/<textarea> inside a custom element (e.g.
// SmartRecruiters' <spl-input>, confirmed live 2026-09-09) that exposes an id/label on the
// wrapper but keeps the actual editable node in its own nested shadow root. Calling the native
// value setter on the wrapper itself throws "Illegal invocation" (it isn't really an
// HTMLInputElement/HTMLTextAreaElement instance even though it may look like one from the
// selector), so if a resolved field turns out not to be one, this unwraps one level into its
// shadow root to find the real editable element before giving up.
function unwrapToEditable(el) {
  if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) return el;
  if (el.shadowRoot) {
    const inner = el.shadowRoot.querySelector("input, textarea");
    if (inner) return inner;
  }
  return el;
}

function fillTextField(rawEl, value) {
  if (value === undefined || value === null || value === "") return false;
  const el = unwrapToEditable(rawEl);
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value")?.set
    || Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, "value")?.set;
  if (setter && (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement)) setter.call(el, String(value));
  else el.value = String(value);
  dispatchChange(el);
  return true;
}

function fillSelectField(el, value, valueMap) {
  if (value === undefined || value === null || value === "") return false;
  const mapped = valueMap ? valueMap[String(value)] : undefined;
  const target = mapped !== undefined ? mapped : value;
  const options = Array.from(el.options || []);
  const match = options.find(
    (o) => o.value === String(target) || o.textContent.trim().toLowerCase() === String(target).trim().toLowerCase()
  );
  if (!match) return false;
  el.value = match.value;
  dispatchChange(el);
  return true;
}

function fillRadioField(field, value) {
  const mapped = field.valueMap ? field.valueMap[String(value)] : value;
  if (mapped === undefined || mapped === null) return false;
  const radios = deepQuerySelectorAll(field.selector);
  for (const radio of radios) {
    if (radio.value === String(mapped) || radio.dataset.label === String(mapped)) {
      radio.click();
      return true;
    }
  }
  return false;
}

function fillCheckboxField(el, value) {
  if (typeof value !== "boolean") return false;
  if (el.checked !== value) el.click();
  return true;
}

// Several ATS providers (confirmed on Greenhouse's Country/Location fields) use a
// React-Select-style combobox: the visible <input role="combobox"> only controls a filter
// list, and setting its value alone (even via the native setter + input event, which works
// for a genuinely plain text input) does not register an actual selection - the underlying
// component only commits a value when a rendered option is clicked. This simulates that:
// type into the input to trigger the filtered list, wait for it to render, then click the
// best-matching option exactly as a real user's next click would.
async function fillComboboxField(el, value, valueMap) {
  if (value === undefined || value === null || value === "") return false;
  const mapped = valueMap ? valueMap[String(value)] : value;
  if (mapped === undefined || mapped === null) return false;
  fillTextField(el, mapped);
  await new Promise((resolve) => setTimeout(resolve, 350));
  const listbox = resolveElement('[role="listbox"]');
  if (!listbox) return true; // no dropdown rendered - treat as a plain text field, already filled
  const options = Array.from(listbox.querySelectorAll('[role="option"]'));
  if (!options.length) return true;
  const needle = String(mapped).trim().toLowerCase();
  const match = options.find((o) => o.textContent.trim().toLowerCase().startsWith(needle)) || options[0];
  match.click();
  return true;
}

// Scans every candidate input/select/textarea on the page (not just mapped ones) so ad hoc
// EEO-style questions a provider's static field map never anticipated (Workday's per-tenant
// screening questions especially) still get caught and reported.
function findAllLikelyEeoFields() {
  const candidates = deepQuerySelectorAll("input, select, textarea");
  const found = [];
  for (const el of candidates) {
    if (el.type === "hidden" || el.type === "submit" || el.type === "button") continue;
    if (window.JAB.isLikelyEeoField(el)) found.push(el);
  }
  return found;
}

function fieldLabelFor(el) {
  // A <label for="id"> lives in the same root (document, or the same shadow root) as the
  // field it labels, since ids are only unique within one root - el.getRootNode() resolves to
  // whichever of those this element is actually in.
  if (el.id) {
    const label = el.getRootNode().querySelector(`label[for="${CSS.escape(el.id)}"]`);
    if (label && label.textContent.trim()) return label.textContent.trim();
  }
  const wrapping = el.closest("label");
  if (wrapping && wrapping.textContent.trim()) return wrapping.textContent.trim();
  // aria-labelledby (confirmed necessary on Rippling - its fields have no <label> at all, only
  // a separate element referenced this way carries the visible question text).
  const labelledby = el.getAttribute("aria-labelledby");
  if (labelledby) {
    const text = labelledby.split(/\s+/)
      .map((id) => el.getRootNode().getElementById?.(id)?.textContent?.trim())
      .filter(Boolean).join(" ");
    if (text) return text;
  }
  return el.name || el.id || el.placeholder || "(unlabeled field)";
}

async function attachFile(inputEl, which, jobId) {
  if (!inputEl) return false;
  const resp = await chrome.runtime.sendMessage({ type: "GET_FILE", jobId, which });
  if (!resp || !resp.ok) return false;
  const binary = atob(resp.base64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
  const file = new File([bytes], resp.filename, { type: resp.mimeType });
  const dt = new DataTransfer();
  dt.items.add(file);
  inputEl.files = dt.files;
  dispatchChange(inputEl);
  return true;
}

async function runFill(config) {
  const applyData = await chrome.runtime.sendMessage({ type: "GET_APPLY_DATA", url: location.href });
  if (!applyData || !applyData.match) {
    window.JAB.showBanner({
      filled: [],
      skippedEeo: [],
      unmapped: [applyData && applyData.error
        ? "Can't reach the ShortList dashboard - start it and click Fill again."
        : `No approved ShortList queue entry matches this page's URL - nothing filled.`],
    });
    return;
  }

  const filled = [];
  const unmapped = [];
  const eeoSkippedLabels = new Set();

  // Skip-scan pass: EEO fields are excluded from filling regardless of whether they happen to
  // be in the provider's own field map.
  const eeoFields = new Set(findAllLikelyEeoFields());
  for (const el of eeoFields) eeoSkippedLabels.add(fieldLabelFor(el));

  for (const field of config.fieldMap || []) {
    const value = resolveValue(applyData.profile, field);
    // Only worth reporting as "unmapped" (needs manual attention) when there was actually a
    // value to place - a field this posting doesn't even have, or one whose profile.json value
    // is simply blank, isn't something the user needs to go do anything about.
    const hasValue = value !== undefined && value !== null && value !== "";
    const el = field.type === "radio" ? null : resolveField(field);

    if (el && eeoFields.has(el)) continue; // already recorded above
    if (!el && field.type !== "radio") {
      if (hasValue) unmapped.push(field.label || field.profilePath);
      continue;
    }

    let ok = false;
    if (field.type === "text") ok = fillTextField(el, value);
    else if (field.type === "combobox") ok = await fillComboboxField(el, value, field.valueMap);
    else if (field.type === "select") ok = fillSelectField(el, value, field.valueMap);
    else if (field.type === "radio") ok = fillRadioField(field, value);
    else if (field.type === "checkbox") ok = fillCheckboxField(el, value);

    if (ok) filled.push(field.label || field.profilePath);
    else if (hasValue) unmapped.push(field.label || field.profilePath);
  }

  // The resume is the most important part of an application: always say what happened to it.
  if (!applyData.has_resume) {
    unmapped.push("Resume - not prepared yet. Click 'Prepare application files' in the extension popup (or Tailor resume in the dashboard), then Fill again.");
  } else {
    const input = config.findResumeInput ? config.findResumeInput() : null;
    if (!input) {
      unmapped.push("Resume - no upload box found on this page; attach it yourself.");
    } else if (await attachFile(input, "resume", applyData.job_id)) {
      filled.push("Resume file");
    } else {
      unmapped.push("Resume - upload failed; attach it yourself");
    }
  }
  // The cover letter is only mentioned when the form has a place for one.
  const coverInput = config.findCoverLetterInput ? config.findCoverLetterInput() : null;
  if (coverInput) {
    if (!applyData.has_cover_letter) {
      unmapped.push("Cover letter - none prepared; attach one yourself if this form needs it.");
    } else if (await attachFile(coverInput, "cover_letter", applyData.job_id)) {
      filled.push("Cover letter file");
    } else {
      unmapped.push("Cover letter - upload failed; attach it yourself");
    }
  }

  window.JAB.showBanner({ filled, skippedEeo: [...eeoSkippedLabels], unmapped });
}

window.JAB.registerProvider = function registerProvider(config) {
  chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
    if (msg.type === "TRIGGER_FILL") {
      runFill(config).then(() => sendResponse({ ok: true }));
      return true;
    }
  });
};
