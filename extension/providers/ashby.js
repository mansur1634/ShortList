// Ashby-hosted application forms (jobs.ashbyhq.com/<company>) - confirmed live 2026-09-09
// against a real posting (jobs.ashbyhq.com/linear/.../application). Ashby's true system
// fields use a stable "_systemfield_*" id/name prefix across every company (name, email,
// resume) - these are the only fields safe to hardcode by selector. Everything else on an
// Ashby form (GitHub/LinkedIn/X links, country, notice period, and any custom screening
// questions) uses a random per-posting field id, so those are matched by label text instead.
window.JAB.registerProvider({
  fieldMap: [
    { template: "{first_name} {last_name}", type: "text", selector: "#_systemfield_name", label: "Name" },
    { profilePath: "email", type: "text", selector: "#_systemfield_email", label: "Email" },
    { profilePath: "links.linkedin", type: "text", label: "LinkedIn", labelMatch: ["linkedin"] },
    { profilePath: "links.github", type: "text", label: "GitHub", labelMatch: ["github"] },
    { profilePath: "address.country", type: "combobox", label: "Country", labelMatch: ["country are you based", "^country$", "^land$", "in welchem land"] },
    { profilePath: "availability.notice_period", type: "text", label: "Notice period", labelMatch: ["notice\\s*period", "kündigungsfrist", "frühestes? eintrittsdatum"] },
  ],
  findResumeInput: () => document.getElementById("_systemfield_resume"),
  findCoverLetterInput: () => document.getElementById("_systemfield_coverletter"),
});
