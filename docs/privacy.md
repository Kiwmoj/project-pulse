# What PULSE holds, and where

This is a factual description of what the software does, kept next to the code
so it can be checked against it. Every claim here is enforced somewhere you can
read, and the file names are given so you can.

**It is not a privacy policy.** If you run a PULSE server you need one of those
with your own name on it, and this is written so you can base it on something
true. It is not legal advice.

---

## Without an account

A fresh install of PULSE talks to nothing. Not a licence check, not an update
check, not an analytics endpoint. It opens no connection at all until a student
either signs in or agrees to usage reports, and if they do neither it never
opens one.

Everything is in one SQLite file:

- Windows: `%LOCALAPPDATA%\Pulse\pulse.db`
- macOS: `~/Library/Application Support/Pulse/pulse.db`
- Linux: `~/.local/share/Pulse/pulse.db`

You can open it with any SQLite tool. There is nothing encrypted or obfuscated
in it, which is a deliberate choice: a student should be able to read their own
records without asking us, and the file is already inside their own user
account, which is the boundary the operating system enforces.

**This means anyone who can log in as that user can read it.** On a shared
family computer, that is everybody who shares the login. PULSE cannot fix that
and does not pretend to; a separate user account is the answer.

---

## With an account

An account is optional and does one thing: it keeps a copy of a student's
records on a PULSE server so they can sign in on another computer and find
their work. It is not a login — the application does not need one.

### What the server is told about a person

| Held | Not held |
|---|---|
| Email address | Full date of birth — only the **year** |
| The name they chose to be called | Home address, phone number |
| The **year** they were born | School name |
| A guardian's email, for under-16s | Anything about their device beyond "Windows computer" / "Mac" |
| Argon2id hash of their password | The password |

The birth year is asked for because the server has to know whether a guardian
must approve the account. A year answers that and is a far smaller thing to
lose in a breach than a date.

The device label is the kind of machine, never its hostname. Hostnames carry
names — `surya-laptop`, `SCHOOL-LAB-12` — and sending one would put a student's
name or their school on a server with no use for either. See
`device_label()` in `pulse/services/registry.py`.

### Age rules

- **Under 13: no account.** Registration is refused. Holding a younger child's
  details needs verifiable parental consent, which is a process rather than a
  checkbox, and this software does not implement one. PULSE still works
  completely on their own computer.
- **13 to 15: a guardian has to approve.** The account is created, and does
  nothing — no syncing, no reports — until a parent or guardian follows a link
  emailed to the address the student gave. Signing in works before that, so the
  student can see why they are waiting and ask for the email again.
- **16 and over: no guardian needed**, unless the server's operator has raised
  the age.

Age is worked out from the year alone and **errs young**: somebody born in the
year that would make them sixteen is treated as fifteen until the next year.
See `age_from_year()` in `server/pulse_server/accounts.py`.

A guardian can withdraw approval later. That stops the copying and signs the
account out. It never touches the records on the student's own computer.

### What is synced, and what is not

Synced: activities, the timetable, workouts and their exercises, logged sets,
focus sessions, assessments, daily check-ins, journal entries and their tags,
quests and their progress, the XP ledger and achievements, and the profile
name.

**Not synced:** preferences. The window position and the chosen theme belong to
the computer, not the student, and copying them would move one machine's window
onto another machine's screen. See `NOT_SYNCED` in
`pulse/data/sync_schema.py`.

Journal entries are synced, and they are the most personal thing in the
database. A student who does not want their diary on a server should not sign
in; there is currently no way to sync training records while holding the
journal back, and saying so is more useful than implying otherwise.

### When two computers disagree

If the same record is changed on two computers before either has synced, the
later change wins and the earlier one is **kept on the server** rather than
dropped. That is a copy of a record a student may have meant to replace, so it
is listed in **Settings → Your account → Earlier versions kept on the
server**, where they can read what it said. Closing the account erases these
with everything else.

### Deleting it

- **Settings → Your account → Sign out** stops syncing. Nothing is deleted
  anywhere, on the server or on the computer.
- **Closing the account** erases the server's copy of every synced record and
  marks the account closed. The records on the computer are untouched.
- The student's own database is deleted by deleting the file, or from
  **Settings → Your data**.

---

## Usage reports

PULSE can send a short report about how the application itself is behaving.
Four rules, each enforced in `pulse/services/telemetry_service.py` and tested
in `tests/test_reporting.py`, with the sending itself in
`pulse/ui/background.py` and tested in `tests/test_background_work.py`:

1. **Nothing is collected before the student has been told.** Until the notice
   has been shown and answered, `record()` drops everything. There is no window
   in which PULSE is collecting because a dialog has not appeared yet.
2. **Nothing is collected when it is off.** Turning it off also empties
   whatever is still queued, so a report cannot leave after the decision to
   stop sending them.
3. **An install is a random id, not a person.** Sixteen hex characters,
   generated on the device, replaceable from Settings. Not the hostname, not
   the username, not a hardware id.
4. **No field that could hold writing is ever declared.** Each event kind has a
   fixed list of fields; anything else is dropped before it is stored, and
   dropped again by the server's own whitelist. A test asserts that no event
   declares a field named `notes`, `title`, `text`, `body`, `message`, `name`
   or `email`.

### When they are sent

Not the moment they happen. Reports are written to a table on this computer
and sent in batches: about eight seconds after PULSE starts, and then roughly
every fifteen minutes while it is open. Syncing runs on the same timer.

That has two consequences worth knowing:

* **Closing PULSE does not flush them.** Quitting must not wait on a network.
  Whatever is queued goes with the next start, which is also why a crash
  report survives the crash that produced it.
* **Nothing is attempted at all until this computer has been pointed at a
  PULSE server.** Not a default address, not localhost. No server entered
  means the timer finds nothing to do and opens no connection.

### What a report contains

- Which screens were opened, and how long they took to draw
- Record counts as numbers — "42 activities, 9 plans"
- Errors and crashes: the **class** of error and the screen it happened on
- PULSE version, operating system, database schema version, install id

### What it never contains

- Anything written: journal entries, notes, session titles
- A name, an email address, or a school
- The records themselves, or anything in the timetable
- Anything at all when reporting is off

Reports go only to the PULSE server set up in Settings. There is no default
server and no PULSE-operated endpoint; if nobody has typed an address, there is
nowhere for a report to go.

**Settings → Erase what this copy has sent** asks the server to delete every
report and message this installation ever sent, and gives the install a new id
so nothing sent afterwards can be joined to anything sent before.

### Written feedback

Separate from automatic reports, and deliberately not gated on them. A student
who switched reporting off has not asked to be unable to report a bug. Feedback
is something they typed, read, and pressed send on. The version and operating
system go with it so a bug can be reproduced; an email address is optional and
the form says that without it nobody can write back.

---

## What this software cannot promise

- **It cannot protect a student from whoever administers their computer.** A
  school laptop's administrator can read the database file.
- **It cannot protect them from whoever runs the server.** Anyone with the
  server's database can read every synced record of every account on it,
  including journal entries. Who that is, is a question about the operator, not
  about this code.
- **Refresh tokens are stored in the local database in plain text.** Anyone who
  can read the database file can therefore use the account until the token is
  revoked. That is the same boundary as the records themselves, which are
  already in that file, so an OS keychain would protect the key to a house
  whose door is already open — but it is worth stating rather than leaving to
  be discovered.
- **Nothing here is encrypted at rest.** Not the local database, not the
  server's.
- **There is no retention limit.** Nothing expires by itself. An operator who
  wants one has to delete rows.
