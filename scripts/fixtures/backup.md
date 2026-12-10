# Issue backup acme/notes — 2025-03-01

Unchanged dump of every issue (open and closed) with all comments, taken before the issue rewrite. Ground truth for checking that no knowledge was lost.

Issues: 14

---

## #1 Set up the test suite

- State: CLOSED (COMPLETED)
- Author: alice
- Created: 2025-01-02T09:00:00Z · Closed: 2025-02-01T10:00:00Z
- Labels: tech-debt
- Parent: – · Sub-issues: –
- Blocked by: – · Blocking: –
- Relates to: –
- URL: https://github.com/acme/notes/issues/1

### Body

There is no test suite yet. Every change is checked by hand.

### Comments (1)

#### Comment 1 — alice, 2025-02-01T10:00:00Z

Done: pytest runs in CI now.

---

## #2 Sync drops edits made offline

- State: OPEN
- Author: bob
- Created: 2025-01-03T09:00:00Z
- Labels: bug
- Parent: – · Sub-issues: –
- Blocked by: – · Blocking: –
- Relates to: –
- URL: https://github.com/acme/notes/issues/2

### Body

## Steps

1. Turn off the network.
2. Edit a note and close the app.
3. Turn the network on and open the app.

The edit is gone. The server copy wins without asking.

### Comments (2)

#### Comment 1 — alice, 2025-01-04T08:00:00Z

Reproduced on Android and iOS. It also happens with two devices.

#### Comment 2 — bob, 2025-01-05T08:00:00Z

Decided: an offline edit must never be dropped silently. A conflict asks the user which version to keep.

---

## #3 Suche findet keine Notizen mit Umlauten

- State: OPEN
- Author: alice
- Created: 2025-01-04T09:00:00Z
- Labels: bug
- Parent: – · Sub-issues: –
- Blocked by: – · Blocking: –
- Relates to: –
- URL: https://github.com/acme/notes/issues/3

### Body

## Problem

Die Suche nach „Größe“ findet keine Notiz, obwohl es drei davon gibt. Mit „Grosse“ werden sie gefunden.

## Ursache

`search.normalize` entfernt alle Zeichen außerhalb von ASCII.

## Entschieden

- Suchen muss Umlaute und ß finden
- Groß- und Kleinschreibung zählt nicht

### Comments (0)

---

## #4 PDF export loses images

- State: OPEN
- Author: bob
- Created: 2025-01-05T09:00:00Z
- Labels: bug
- Parent: – · Sub-issues: –
- Blocked by: – · Blocking: –
- Relates to: –
- URL: https://github.com/acme/notes/issues/4

### Body

A note with pictures exports to a PDF without them. The text is there, the pictures are blank boxes.

Expected: every picture of the note is in the PDF.

### Comments (1)

#### Comment 1 — alice, 2025-01-06T08:00:00Z

Only pictures pasted from the clipboard are lost; uploaded files work.

---

## #5 Images are missing in exported PDFs

- State: OPEN
- Author: alice
- Created: 2025-01-07T09:00:00Z
- Labels: bug
- Parent: – · Sub-issues: –
- Blocked by: – · Blocking: –
- Relates to: –
- URL: https://github.com/acme/notes/issues/5

### Body

Exported PDFs have empty boxes where the images should be. Large images are cut off at the page border, too.

### Comments (0)

---

## #6 Editor review findings

- State: OPEN
- Author: alice
- Created: 2025-01-08T09:00:00Z
- Labels: documentation, tech-debt
- Parent: – · Sub-issues: –
- Blocked by: – · Blocking: –
- Relates to: –
- URL: https://github.com/acme/notes/issues/6

### Body

Found while reviewing the editor.

**Findings:**
- The toolbar hides behind the keyboard on small phones. Users cannot reach bold or lists.
- Undo forgets everything after the app goes to the background.
- The help page still shows the old toolbar.
- There is no test for pasting tables.

**Open:**
- Maybe a floating toolbar would help, not decided.

### Comments (3)

#### Comment 1 — bob, 2025-01-09T08:00:00Z

The undo problem loses real work: a user lost an hour of notes last week.

#### Comment 2 — alice, 2025-01-10T08:00:00Z

Decided: undo must survive a switch to another app.

#### Comment 3 — bob, 2025-01-11T08:00:00Z

Thanks, the help page is a quick fix.

---

## #7 Idea: voice notes

- State: OPEN
- Author: bob
- Created: 2025-01-12T09:00:00Z
- Labels: enhancement, question
- Parent: – · Sub-issues: –
- Blocked by: – · Blocking: –
- Relates to: –
- URL: https://github.com/acme/notes/issues/7

### Body

What if a note could be spoken instead of typed? Could be nice on the go.

### Comments (0)

---

## #8 Share notes with other people

- State: OPEN
- Author: alice
- Created: 2025-01-13T09:00:00Z
- Labels: enhancement
- Parent: – · Sub-issues: #9
- Blocked by: – · Blocking: –
- Relates to: –
- URL: https://github.com/acme/notes/issues/8

### Body

Notes can only be read by their author. Families and teams want to share them.

### Comments (0)

---

## #9 Share a note by link

- State: OPEN
- Author: alice
- Created: 2025-01-14T09:00:00Z
- Labels: –
- Parent: #8 · Sub-issues: –
- Blocked by: – · Blocking: #10
- Relates to: –
- URL: https://github.com/acme/notes/issues/9

### Body

a link that opens the note read-only.
whoever has the link can read it, nobody can edit it.

### Comments (0)

---

## #10 Show shared notes in the sidebar

- State: OPEN
- Author: bob
- Created: 2025-01-15T09:00:00Z
- Labels: enhancement
- Parent: – · Sub-issues: –
- Blocked by: #9 · Blocking: –
- Relates to: #11
- URL: https://github.com/acme/notes/issues/10

### Body

Notes shared with me do not appear anywhere. The sidebar should list them in their own section.

### Comments (0)

---

## #11 Sidebar is slow with many folders

- State: OPEN
- Author: bob
- Created: 2025-01-16T09:00:00Z
- Labels: tech-debt
- Parent: – · Sub-issues: –
- Blocked by: – · Blocking: –
- Relates to: #10
- URL: https://github.com/acme/notes/issues/11

### Body

With 500 folders the sidebar takes four seconds to open. Every folder is loaded at once.

### Comments (0)

---

## #12 Dark mode for the login page

- State: CLOSED (NOT_PLANNED)
- Author: alice
- Created: 2025-01-17T09:00:00Z · Closed: 2025-01-20T09:00:00Z
- Labels: enhancement
- Parent: – · Sub-issues: –
- Blocked by: – · Blocking: –
- Relates to: –
- URL: https://github.com/acme/notes/issues/12

### Body

The login page is always light.

### Comments (0)

---

## #13 Attachments over 10 MB fail without a message

- State: OPEN
- Author: alice
- Created: 2025-01-18T09:00:00Z
- Labels: bug
- Parent: – · Sub-issues: –
- Blocked by: – · Blocking: –
- Relates to: –
- URL: https://github.com/acme/notes/issues/13

### Body

Attaching a file over 10 MB shows a spinner forever. No error appears and the file is not attached.

The user must see why the file was not attached.

### Comments (0)

---

## #14 Tags cannot be renamed

- State: OPEN
- Author: bob
- Created: 2025-01-19T09:00:00Z
- Labels: enhancement
- Parent: – · Sub-issues: –
- Blocked by: – · Blocking: –
- Relates to: –
- URL: https://github.com/acme/notes/issues/14

### Body

A tag with a typo can only be deleted and created again. Every note loses the tag on the way.

### Comments (0)

