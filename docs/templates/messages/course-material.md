---
# Copy to data/mailbox/messages/Course-Material/cm-NNN.md, fill every field, then delete these # comment lines.
file_id: cm-NNN                       # next unused 3-digit number; must equal the file name
label: Course-Material
from: "First Last <f.last@northeastern.example>"   # instructor, TA or classmate; add them to contacts.yaml
to: ["Student <student@northeastern.example>"]
date: 2026-MM-DDTHH:MM:00-05:00       # unquoted; between 2026-09-01T00:00:00-05:00 and 2026-11-20T12:00:00-05:00
subject: "Short subject line"
attachments:                          # delete this key and the next line if there is no attachment
  - {attachment_id: a1, filename: name.pdf, mime_type: application/pdf, text: "What text extraction would return. An in fact with location attachment goes here."}
reviewed_by: []                       # the reviewer adds their name
---
Hi all,

[First paragraph, within the first 400 characters of the body. An in fact with location "excerpt" goes here.]

[Later paragraphs. An in fact with location "body" goes after character 400.]

[Sign-off name]
