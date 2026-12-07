// Workable-hosted application forms (apply.workable.com/<company>) - confirmed live
// 2026-09-09 against a real posting (apply.workable.com/amazingcarecareers/j/.../apply).
// Unlike Greenhouse/Lever/Ashby, Workable's core identity fields (name/email/phone/address)
// are plain text inputs, not comboboxes - confirmed no combobox/listbox role on address, city,
// postcode or country here. Per-posting custom questions use "CA_<number>"/"QA_<number>"
// naming (random per posting), so anything beyond the fixed core fields below would need
// label-text matching, same as the other providers.
window.JAB.registerProvider({
  fieldMap: [
    { profilePath: "first_name", type: "text", selector: "#firstname", label: "First name" },
    { profilePath: "last_name", type: "text", selector: "#lastname", label: "Last name" },
    { profilePath: "email", type: "text", selector: "#email", label: "Email" },
    { profilePath: "phone", type: "text", selector: 'input[name="phone"]', label: "Phone" },
    { profilePath: "address.city", type: "text", selector: "#city", label: "City" },
    { profilePath: "address.zip", type: "text", selector: "#postcode", label: "Postcode" },
    { profilePath: "address.country", type: "text", selector: "#country", label: "Country" },
  ],
  // Workable's "cover_letter" field observed on this posting is a plain textarea for typed
  // text, not a file upload - there is no file input to attach the generated .docx to, and
  // typing its content in would mean extracting text from that file, which is out of scope
  // (the extension never authors or reads resume/cover-letter content, only uploads the file
  // Claude/build_resume.py already produced). Left unmapped; the user pastes/writes it in
  // themselves if the posting asks for one.
  findResumeInput: () => document.querySelector('input[type="file"]'),
});
