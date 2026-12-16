# PULSE - user guide

Pulse keeps what you actually do: the sessions you record, the timetable you
keep, the focus time you spend, how you felt that day. Everything it shows is
counted from those records. It invents nothing, compares you with nobody, and
keeps all of it in one file on this computer.

Nothing here is medical advice, and no number on any page is a verdict on
you.

---

## Getting around

The rail down the left side holds the ten pages. `Ctrl+1` … `Ctrl+9` jump
straight to the first nine; the search box in the header looks across
activities, plans, exams, journal entries and settings at once.

| Page | What it is for |
| --- | --- |
| **Command Center** | Today: what is timetabled, what you have recorded, what is next. |
| **Activity** | Everything you have recorded, newest first, with filters and a search box. |
| **My Schedule** | Your weekly timetable, drawn as a calendar. |
| **Training** | Plans you write, treadmill sessions, and the strength lab. |
| **Study** | A focus timer, your exams, and the days they fall on. |
| **Recovery** | The daily check-in: sleep, soreness, energy, mood. |
| **Achievements** | Experience, levels, the achievement collection, personal quests. |
| **Analytics** | Patterns across weeks and months, your journey, your records, the weekly report. |
| **Journal** | What you wrote, with tags and milestones. |
| **Settings** | Appearance, the week, your name, and everything about your data. |

---

## Recording what you did

**Activity → Record activity.** Pick the kind, give it a title, say when it
happened and how long it lasted. Distance, pace, calories and notes are
optional; what you leave out is left out rather than guessed at.

A session you recorded can be edited or deleted from its row in the feed.
Deleting one takes with it the sets logged against it and the experience it
earned - Pulse tells you so before it does anything.

Pulse starts with a library of **249 movements and 26 plans** already in
it - ordinary things a school gym, a park or a bedroom floor allow. It is
not every exercise there is; nobody has that list. Everything in it is
yours to rename, re-group or delete, and nothing you change is put back by
an update. If you ever clear it out and want it again, the button is in the
empty state of **Training → Plans** or **Training → Strength**.

**Training → Plans** is where you write a plan: a list of exercises with sets
and reps. Following one later records a session against it, which is how the
plan library learns how often you actually use each plan.

**Training → Treadmill** records distance, incline and duration.
**Training → Strength** keeps your exercise catalogue and the sets you log,
so the progression lines in Analytics have something to draw.

**Study** runs a focus timer and keeps your exams and deadlines. Focus time
is recorded and charted, and it earns nothing: there are no study points, no
streak to protect, and nothing to fall behind.

**Recovery** is one short check-in a day: how you slept, how sore you are,
your energy and your mood. It is a record of how you felt, not a readiness
score, and Pulse never tells you to train or not to train on the strength of
it.

---

## Making sense of it

**Analytics** draws from what is stored and says so.

- A week with nothing in it is drawn as an empty slot, never skipped, so a
  quiet fortnight cannot look like a short one.
- Nothing is compared with anybody else: no rank, no percentile, no average
  student. The only comparison is with your own earlier weeks, and the page
  names which weeks those are.
- A section with nothing behind it says so in words rather than drawing an
  empty chart.

**Journey** is everything you have recorded, in order, grouped by month.
**Records** are your own personal bests - the longest session, the busiest
week, the heaviest set of each movement - reported as something that happened
on a day, not as a bar to clear again.

**Report** assembles one week: what you did, a day-by-day table that prints
the blank days too, your focus sessions, quests, achievements and your own
journal highlights. Pulse never writes a highlight for you. Any week can be
saved as a PDF or a CSV, wherever you choose to put it.

---

## Experience, levels and quests

Experience points describe records, not effort: every award points at
something stored - a session, a week of sessions - and the whole rule book is
printed on the page beside what each rule has actually paid out. There is no
hidden multiplier.

Delete a session and its points go with it; edit one and it is re-valued.
That is deliberate: the ledger is a description of your records, so it has to
follow them.

Personal quests are small goals you take on yourself. Pulse suggests a few
from what you already do, you choose whether to accept, and a quest you no
longer want can be abandoned without a penalty.

---

## Your data

Everything lives in `%LOCALAPPDATA%\Pulse\pulse.db`. Settings shows the path.

**Settings → Your data** has four controls:

| Control | What it does |
| --- | --- |
| **Save a backup** | Writes every record to a plain JSON file where you choose. You can read it yourself. |
| **Restore from a backup** | Replaces what is stored with what the file holds. It says what it will replace and what the file cannot restore before anything changes, and copies your current records first. |
| **Export as CSV** | One table, exactly as it is stored, for a spreadsheet. |
| **Delete my records / Delete everything** | Removes what you recorded, or that plus your name and preferences. A full backup is written first and Pulse tells you where it is. |

A restore and a deletion each write a copy of what was there to
`%LOCALAPPDATA%\Pulse\backups\` before they touch anything, so either can be
undone from **Restore from a backup**. Nothing is kept anywhere else: there is
no cloud, no account, and nothing is uploaded.

---

## Settings worth knowing

- **Appearance** - two densities, Comfortable and Compact. There is no theme
  picker: Pulse has one look. Below 960 pixels wide the sidebar becomes a
  rail of icons, and the window never opens larger than your screen. The
  smallest window Pulse lays out properly in is 860 by 560.
- **Week starts on** - Monday or Sunday, used by every weekly figure.
- **Ask before closing** - a confirmation when you quit.
- **Your name** - used for the greeting on the Command Center. Nothing else
  about you is asked for or stored.

---

## If something goes wrong

Pulse writes a log to `%LOCALAPPDATA%\Pulse\logs\pulse.log`. If it cannot
start, the message names the file your records are in and points at Restore
from a backup; nothing is deleted when a start fails.

To check the database without opening a window, run `PULSE.exe --check` (or
`python -m pulse --check` from the source). It prints the schema version, how
many records are stored and the result of SQLite's own integrity check.
