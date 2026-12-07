// Greenhouse-hosted application forms (job-boards.greenhouse.io / boards.greenhouse.io /
// <company>.greenhouse.io) - confirmed live 2026-09-09 against a real posting
// (job-boards.greenhouse.io/grafanalabs/jobs/6092955004). The core identity fields below use
// fixed, stable ids that are the same across every company on Greenhouse (this is one shared
// hosted widget, not a per-company custom form). The per-posting "custom questions" section
// (work authorization, sponsorship, LinkedIn, etc.) uses a RANDOM id per job posting
// (e.g. "question_19017348004") that is NOT stable across postings, so those are matched by
// their visible label text instead via labelMatch. Confirmed live: Country and Location are
// React-Select comboboxes (role="combobox"), not plain text inputs, hence type: "combobox".
window.JAB.registerProvider({
  fieldMap: [
    { profilePath: "first_name", type: "text", selector: "#first_name", label: "First name" },
    { profilePath: "last_name", type: "text", selector: "#last_name", label: "Last name" },
    { profilePath: "email", type: "text", selector: "#email", label: "Email" },
    { profilePath: "phone", type: "text", selector: "#phone", label: "Phone" },
    { profilePath: "address.country", type: "combobox", selector: "#country", label: "Country" },
    { profilePath: "address.city", type: "combobox", selector: "#candidate-location", label: "Location" },
    {
      profilePath: "links.linkedin", type: "combobox", label: "LinkedIn Profile",
      labelMatch: ["linkedin"],
    },
    {
      profilePath: "links.portfolio", type: "combobox", label: "Website",
      labelMatch: ["^website$"],
    },
    {
      // Confirmed 2026-09-10: this is a per-company custom question, not a Greenhouse platform
      // standard, so its exact wording varies - Grafana Labs asked "Are you currently eligible
      // to work in your country of residence?" (matched fine), but Reddit asked "Are you
      // currently authorized to work in the U.S.?" (didn't match "eligible to work" at all,
      // leaving this required field silently unfilled - exactly what the user hit). Broadened
      // to the common phrasings instead of just one company's wording.
      profilePath: "work_authorization.authorized_to_work_in_us", type: "combobox",
      label: "Authorized/eligible to work",
      labelMatch: ["authorized to work", "eligible to work", "legally.*work", "right to work",
                   "arbeitserlaubnis", "arbeitsgenehmigung", "aufenthaltstitel", "berechtigt.*zu arbeiten"],
      valueMap: { true: "Yes", false: "No" },
    },
    {
      profilePath: "work_authorization.requires_sponsorship_now_or_future", type: "combobox",
      label: "Requires visa sponsorship",
      labelMatch: ["visa sponsorship", "require.*sponsorship", "visum", "blue card", "arbeitsvisum"],
      valueMap: { true: "Yes", false: "No" },
    },
  ],
  findResumeInput: () => document.getElementById("resume"),
  findCoverLetterInput: () => document.getElementById("cover_letter"),
});
