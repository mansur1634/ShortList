// SmartRecruiters-hosted "Easy Apply" forms (jobs.smartrecruiters.com/.../oneclick-ui/...) -
// confirmed live 2026-09-09 against a real posting. IMPORTANT: unlike every other provider
// built so far, SmartRecruiters renders every real form field inside multiple layers of OPEN
// shadow DOM (web components) - this only works because the shared fill-engine's
// resolveElement/resolveByLabelText/findAllLikelyEeoFields all pierce shadow roots
// (deepQuerySelector/deepQuerySelectorAll). first/last name, email and the social/link fields
// use stable semantic ids across postings; city and phone use auto-generated sequential
// "spl-form-element_N" ids that are NOT stable across different postings, so those are
// matched by label text instead.
window.JAB.registerProvider({
  fieldMap: [
    { profilePath: "first_name", type: "text", selector: "#first-name-input", label: "First name" },
    { profilePath: "last_name", type: "text", selector: "#last-name-input", label: "Last name" },
    { profilePath: "email", type: "text", selector: "#email-input", label: "Email" },
    { profilePath: "email", type: "text", selector: "#confirm-email-input", label: "Confirm email" },
    { profilePath: "address.city", type: "text", label: "City", labelMatch: ["^city$", "^(stadt|ort|wohnort)$"] },
    { profilePath: "phone", type: "text", label: "Phone", labelMatch: ["phone", "telefon"] },
    { profilePath: "links.linkedin", type: "text", selector: "#linkedin-input", label: "LinkedIn" },
    { profilePath: "links.portfolio", type: "text", selector: "#website-input", label: "Website" },
  ],
  findResumeInput: () => window.JAB.deepQuerySelector('input[type="file"]'),
});
