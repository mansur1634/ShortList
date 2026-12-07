// Lever-hosted application forms (jobs.lever.co/<company>) - confirmed live 2026-09-09
// against a real posting (jobs.lever.co/zoox/.../apply). Lever's standard/built-in fields use
// stable `data-qa` attributes across every company (this is one shared hosted widget); any
// per-posting custom "additional cards" questions use a random card id per posting (like
// Greenhouse's random question ids) and are out of scope here since profile.json has nothing
// generic to map them to. Lever's own EEO section is wrapped in <div data-qa="eeo-section">,
// which the shared eeo-denylist's structural check catches independently of label wording.
// The location field showed no autocomplete listbox on a synthetic input event in testing
// (real typing may still trigger one) - "combobox" type is still used so it degrades safely
// either way: it fills the visible text either way, and clicks a suggestion if one appears.
window.JAB.registerProvider({
  fieldMap: [
    { template: "{first_name} {last_name}", type: "text", selector: '[data-qa="name-input"]', label: "Full name" },
    { profilePath: "email", type: "text", selector: '[data-qa="email-input"]', label: "Email" },
    { profilePath: "phone", type: "text", selector: '[data-qa="phone-input"]', label: "Phone" },
    { profilePath: "address.city", type: "combobox", selector: '[data-qa="location-input"]', label: "Current location" },
    { profilePath: "links.linkedin", type: "text", selector: 'input[name="urls[LinkedIn]"]', label: "LinkedIn URL" },
    { profilePath: "links.portfolio", type: "text", selector: 'input[name="urls[Other]"]', label: "Other website" },
  ],
  findResumeInput: () => document.querySelector('[data-qa="input-resume"]'),
  findCoverLetterInput: () => document.querySelector('[data-qa="input-cover_letter"]'),
});
