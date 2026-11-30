---
# Copy to data/mailbox/messages/Registrar/rg-NNN.md, fill every field, then delete these # comment lines.
file_id: rg-NNN                       # next unused 3-digit number; must equal the file name
label: Registrar
from: "Office of the University Registrar <registrar@northeastern.example>"
# For tuition billing only, use instead: from: "Bursar's Office <bursar@northeastern.example>"
to: ["Student <student@northeastern.example>"]
date: 2026-MM-DDTHH:MM:00-05:00       # unquoted; between 2026-09-01T00:00:00-05:00 and 2026-11-20T12:00:00-05:00
subject: "Short subject line"
attachments:                          # delete this key and the next line if there is no attachment
  - {attachment_id: a1, filename: name.pdf, mime_type: application/pdf, text: "Supporting text only. An out fact never sits here alone."}
reviewed_by: []
---
Dear student,

[The out fact goes here, on ONE line, within the first 400 characters. No line break, double quote or backslash inside the matched text.]

[Optional further paragraphs: routine detail.]

Office of the University Registrar
