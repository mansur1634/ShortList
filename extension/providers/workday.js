// Workday-hosted application forms (<tenant>.wd#.myworkdayjobs.com).
//
// UNVERIFIED - unlike every other provider module in this folder, this one was NOT confirmed
// against a real live form. Every Workday tenant tried (NVIDIA, Salesforce - both "Apply
// Manually", no resume) requires creating an account or signing in BEFORE the "My Information"
// step (where these fields would actually live) is ever reachable - there is no guest-apply
// path. Creating an account/entering a password to get past that gate is a hard line this
// project does not cross, even for testing, so the selectors below could not be inspected
// live the way Greenhouse/Lever/Ashby/Workable/SmartRecruiters/Rippling's were.
//
// What's below is Workday's well-documented, widely-used `data-automation-id` convention for
// its own standard "My Information" fields (the same convention numerous existing job-autofill
// tools rely on) - reasonable as a starting point, but treat it as a draft to verify once you
// (signed into your own Workday account) actually load the extension against a real posting,
// not as confirmed working the way the rest of this folder is. If a selector below turns out
// wrong, that just means those specific fields silently go unmapped (fail-safe - nothing wrong
// gets written), and the review banner will list them as unmapped for you to fill by hand.
//
// Per the project plan, Workday is intentionally scoped to only these common fields - it also
// varies more than any other provider per-tenant (custom multi-step wizards, employer-specific
// screening questions), so per-tenant custom questions are deliberately left unmapped here
// rather than guessed.
window.JAB.registerProvider({
  fieldMap: [
    { profilePath: "first_name", type: "text", selector: '[data-automation-id="legalNameSection_firstName"]', label: "First name" },
    { profilePath: "last_name", type: "text", selector: '[data-automation-id="legalNameSection_lastName"]', label: "Last name" },
    { profilePath: "address.city", type: "text", selector: '[data-automation-id="addressSection_city"]', label: "City" },
    { profilePath: "address.zip", type: "text", selector: '[data-automation-id="addressSection_postalCode"]', label: "Postal code" },
    { profilePath: "address.country", type: "combobox", selector: '[data-automation-id="countryDropdown"]', label: "Country" },
    { profilePath: "phone", type: "text", selector: '[data-automation-id="phone-number-input"]', label: "Phone number" },
  ],
  findResumeInput: () => window.JAB.deepQuerySelector('[data-automation-id="file-upload-input-ref"]'),
});
