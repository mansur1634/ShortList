// Rippling-hosted application forms (ats.rippling.com/<company>/jobs/.../apply) - confirmed
// live 2026-09-09 against a real posting. Rippling randomizes both the `name` attribute and
// the `id` (sequential "field-N", not stable across postings) on every field, so neither can
// be hardcoded - but every field also carries a stable, semantic `data-input` attribute (and
// file inputs carry `data-testid="input-resume"`/`"input-cover_letter"`), which is what this
// module targets instead. Two of its custom questions turned out to be EEO fields ("Pronouns",
// "Please identify your race") labeled only via aria-labelledby pointing at a separate element
// - no <label> or wrapping label at all - which is what led to adding aria-labelledby support
// to the shared eeo-denylist/fill-engine label lookups; both are correctly caught by that now.
window.JAB.registerProvider({
  fieldMap: [
    { profilePath: "first_name", type: "text", selector: '[data-input="first_name"]', label: "First name" },
    { profilePath: "last_name", type: "text", selector: '[data-input="last_name"]', label: "Last name" },
    { profilePath: "email", type: "text", selector: '[data-input="email"]', label: "Email" },
    { profilePath: "phone", type: "text", selector: '[data-input="phone_number"]', label: "Phone number" },
    { profilePath: "links.linkedin", type: "text", selector: '[data-input="linkedin_link"]', label: "LinkedIn Link" },
  ],
  findResumeInput: () => window.JAB.deepQuerySelector('[data-testid="input-resume"]'),
  findCoverLetterInput: () => window.JAB.deepQuerySelector('[data-testid="input-cover_letter"]'),
});
