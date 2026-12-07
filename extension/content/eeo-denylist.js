// Shared across every provider module. Runs against EVERY field on the page before the fill
// engine writes anything to it - not just fields a provider module explicitly mapped - so it
// also catches ad hoc/unmapped EEO-style questions (Workday in particular tends to have
// per-tenant custom screening questions no static field map could anticipate). Fails safe:
// any match skips the field. A false-positive skip just means the user fills it in themselves,
// which is the safe direction; this list should only ever grow, never shrink to "fix" a
// false positive.
window.JAB = window.JAB || {};

const EEO_KEYWORDS = [
  "gender", "sex", "race", "ethnicity", "ethnic", "veteran", "disability", "disabled",
  "sexual orientation", "pronoun", "lgbt", "transgender", "protected class", "eeo",
  "equal employment", "voluntary self-identification", "self-identify", "hispanic or latino",
  "military status", "national origin", "religion", "genetic information",
  // Greenhouse's default veteran-status question is often labeled with this generic phrase
  // rather than the word "veteran" itself (confirmed live on a real Greenhouse posting,
  // 2026-09-09) - the actual classification only appears in the dropdown's options, which
  // aren't inspected here, so the euphemistic label is matched directly instead.
  "which of the following best describes you",
  // German application forms (Personio, softgarden, German Workday/SmartRecruiters tenants): the
  // same protected characteristics as the AGG (Germany's equal-treatment law) lists. "Anrede"
  // (Herr/Frau/divers) states gender, and birth date or age is protected too. Substrings, like
  // the English ones - a false positive only means you fill that field yourself.
  "geschlecht", "anrede", "herkunft", "ethnisch", "ethnie", "konfession", "religionszugehörigkeit",
  "weltanschauung", "behinderung", "schwerbehinder", "gleichgestellt", "familienstand",
  "sexuelle orientierung", "sexuelle identität", "staatsangehörigkeit", "nationalität",
  "geburtsdatum", "geburtsjahr", "geburtsort", "lebensalter", "ihr alter", "dein alter", "pronomen",
];

function normalize(s) {
  return (s || "").toLowerCase().replace(/[_-]/g, " ").trim();
}

function fieldSignalText(el) {
  const parts = [];
  if (el.getAttribute("aria-label")) parts.push(el.getAttribute("aria-label"));
  if (el.name) parts.push(el.name);
  if (el.id) parts.push(el.id);
  if (el.placeholder) parts.push(el.placeholder);
  if (el.getAttribute("data-input")) parts.push(el.getAttribute("data-input"));
  if (el.getAttribute("data-testid")) parts.push(el.getAttribute("data-testid"));
  // Associated <label for="id"> - resolved relative to el.getRootNode() (the element's own
  // shadow root, if it's inside one, otherwise the document) since ids are only unique within
  // one root. A plain document.querySelector here would find nothing for a field rendered
  // inside a shadow root (confirmed necessary on SmartRecruiters' web-component-based form).
  if (el.id) {
    const label = el.getRootNode().querySelector(`label[for="${CSS.escape(el.id)}"]`);
    if (label) parts.push(label.textContent);
  }
  // aria-labelledby (confirmed necessary on Rippling: its "Pronouns" and "Please identify your
  // race" fields have no <label for>/wrapping label at all - the only link to their visible
  // text is aria-labelledby pointing at a separate element by id). Missing this pattern would
  // have let two real EEO fields through undetected.
  const labelledby = el.getAttribute("aria-labelledby");
  if (labelledby) {
    for (const id of labelledby.split(/\s+/)) {
      const labelEl = el.getRootNode().getElementById?.(id);
      if (labelEl) parts.push(labelEl.textContent);
    }
  }
  // Nearest ancestor label (some ATS widgets wrap input in <label>...</label>)
  const wrappingLabel = el.closest("label");
  if (wrappingLabel) parts.push(wrappingLabel.textContent);
  // Common "question text" containers a few rows up, in case the label isn't a real <label>
  const fieldset = el.closest("fieldset, [role='group'], .field, .application-question");
  if (fieldset) {
    const legend = fieldset.querySelector("legend, .field-label, label, [class*='label']");
    if (legend) parts.push(legend.textContent);
  }
  return normalize(parts.join(" "));
}

// Belt-and-suspenders structural check: some ATS providers wrap their whole EEO block in a
// clearly-named container even when individual field labels are euphemistic (confirmed on
// Lever: the entire demographic section sits inside <div data-qa="eeo-section">). Catching
// the container means every field inside it is skipped even if a future provider phrases a
// question in a way the keyword list hasn't seen yet.
function isInsideEeoContainer(el) {
  return !!el.closest('[data-qa*="eeo" i], [class*="eeo" i], [id*="eeo" i]');
}

window.JAB.isLikelyEeoField = function isLikelyEeoField(el) {
  if (isInsideEeoContainer(el)) return true;
  const text = fieldSignalText(el);
  if (!text) return false;
  return EEO_KEYWORDS.some((kw) => text.includes(kw));
};
