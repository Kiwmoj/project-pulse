# PULSE

**Fitness, movement and productivity for students — on the Windows desktop.**

This build carries the application shell and design system, the local
database, and nine working modules: the **Command Center** dashboard, the
**Activity** feed, **My Schedule**, the weekly calendar, **Training**, the plan
library, **Study**, a focus timer alongside exams and the days they fall on,
**Recovery**, the daily check-in, **Achievements**, the experience, levels,
achievement collection and personal quests, **Journal**, the written record,
and **Analytics**, the patterns across weeks and months.

Pulse runs entirely on the machine it is installed on. It opens no network
connections and every record stays in a local SQLite file.

**Version 1.0.0.** It ships as a Windows application built with PyInstaller,
or runs from the source. What it cannot do is written down rather than left
to be discovered: see [Known limitations](#known-limitations).

![The Command Center, showing a week of recorded activity](docs/screenshots/command-center.png)

| | |
| --- | --- |
| ![The activity feed](docs/screenshots/activity.png) | ![The analytics studio](docs/screenshots/analytics.png) |
| **Activity** - everything recorded, newest first, with filters that narrow it rather than hide it | **Analytics** - patterns across weeks and months, counted from the records and never estimated |
| ![The training library](docs/screenshots/training.png) | ![The same dashboard on an 880-pixel window](docs/screenshots/narrow-window.png) |
| **Training** - reusable plans, the treadmill log and the strength lab | **A small screen** - the sidebar becomes a rail of icons, the cards reflow, and nothing is cut off |

<sub>Every figure in these is counted from the sample records that
`--seed-demo` writes. `docs/screenshots/` holds the full set.</sub>

---

## Running it on Windows 10 / 11

Full instructions, including how to build the executable: **[docs/installation.md](docs/installation.md)**.
A guide to using Pulse: **[docs/user-guide.md](docs/user-guide.md)**.
Putting it on the Microsoft Store: **[docs/microsoft-store.md](docs/microsoft-store.md)**.
Putting it on the Mac App Store: **[docs/mac-app-store.md](docs/mac-app-store.md)**.
On a phone: **[docs/phone.md](docs/phone.md)** - a companion web page, not an app.

### From a build

Copy the **`PULSE`** folder somewhere you will keep it and double-click
**`PULSE.exe`**. Nothing is installed and nothing writable is kept in that
folder, so replacing it with a newer build leaves every record in place.

### From the source

Double-click **`run_pulse.bat`**. On first run it creates a `.venv`, installs
the dependencies and starts the application; afterwards it just starts it.

### Building the Windows application

```powershell
python -m pip install pyinstaller
python tools/build_windows.py
```

`tools/build_windows.py` renders `pulse/assets/pulse.ico` from the brand mark,
writes the version resource from `APP_VERSION`, and runs PyInstaller over
`pulse.spec`. The result is `dist\PULSE\PULSE.exe` with its libraries beside
it, about 170 MB. The spec carries `pulse/assets` into the bundle and
`pulse.config.paths` reads them from there when the application is frozen;
the database and the logs stay in `%LOCALAPPDATA%\Pulse` either way, so no
student record is ever written inside the installation folder.

### Manual route

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pulse
```

Requires Python 3.11 or newer.

### Command-line options

| Command | What it does |
| --- | --- |
| `python -m pulse` | Start the desktop application. |
| `python -m pulse --check` | Open and migrate the database, print its state, exit. No window. |
| `python -m pulse --data-dir PATH` | Keep the database and logs somewhere else (portable use, testing). |
| `python -m pulse --log-level DEBUG` | Raise the console and file log level. |
| `python -m pulse --seed-demo` | **Development only.** Write a fortnight of sample records so the dashboard can be inspected with data. |
| `python -m pulse --version` | Print the version. |

`--seed-demo` exists so developers can see the dashboard populated. The
application itself never writes sample data: a real installation starts empty
and says so.

### Where your data lives

| | |
| --- | --- |
| Database | `%LOCALAPPDATA%\Pulse\pulse.db` |
| Log file | `%LOCALAPPDATA%\Pulse\logs\pulse.log` |

Both paths are shown on the Settings page, which also has a button to open the
folder. Setting the `PULSE_DATA_DIR` environment variable moves everything.

---

## What this build contains

### Application shell
* Frameless window with a custom header, own minimise / maximise / close
  controls, drag-to-move and edge resizing handed to Windows itself
  (`startSystemMove` / `startSystemResize`), so snapping behaves natively.
* Persistent sidebar navigation across ten pages, with `Ctrl+1`…`Ctrl+9`
  shortcuts - Settings is tenth and has no number, because `Ctrl+0` means
  "reset zoom" nearly everywhere else - plus `F5` to reload the current page,
  `Ctrl+K` for search and `F1` for the list of all of them. Pages fade in over
  130 ms; the incoming page is interactive throughout.
* Global search in the header over activities, the timetable and training
  plans, with keyboard selection. It searches the tables that hold records
  today and does not pretend to search the modules that store nothing yet.
* A profile control showing who the data belongs to and that it is held on
  this device. There is no notification area: nothing in the application
  raises notifications, and a bell that can never ring is decoration.
* Minimum window size 1024×680; layouts reflow rather than clip. The header
  sheds the date, then the search field, as the window narrows. Window
  position, size and maximised state are restored on the next launch, and a
  position on a monitor that is no longer attached is discarded.

### Command Center
A dashboard built from one snapshot read, plus the recommendation engine:

* a greeting, the date, and one sentence summarising the day so far;
* this week's activity — active time, sessions, how many days of seven had
  something recorded, and the current streak;
* an interactive weekly chart: hover any day for its breakdown, click a day to
  open it in the feed;
* today's timetable as a timeline, with the free gaps between commitments;
* recent activities with type, date, duration and distance where it applies;
* **school and how you are** — focus time recorded today, the nearest exam
  with its countdown, and what today's check-in said, each read from its own
  table and each linking to the page it came from. When no check-in has been
  answered the card says so and offers to open one, rather than guessing;
* **suggested activities, each with the reason it was suggested** — the free
  period it fills, the average it compares against, or the commitment it
  follows. Nothing is suggested from an empty database.

Every section that has nothing to show renders an empty state explaining what
will fill it. **No figure on this page is fabricated**, and the page re-reads
the database whenever it is shown, refreshed or the date rolls over.

### Activity
The full history, grouped by day: name, category, date, duration, distance and
pace where the activity type supports them, and notes. A treadmill session
carries its gradient and shows average speed instead of pace, which is what
the machine reports. Search, filter by type
(each chip carries its own count, and a type with no records is disabled),
filter by period and sort four ways. Activities are recorded, edited and
deleted here through the custom forms. "Nothing recorded yet" and "nothing
matches these filters" are different states and say different things.

### My Schedule
The weekly timetable as a calendar. A week grid of seven day columns against
an hour scale, where clashing commitments are placed side by side rather than
on top of each other, and a day view that lists one day with the free time
between its commitments called out. Click a commitment to edit it, or an empty
slot to add one at that day and time. Categories — lesson, study, sport, club,
exam, other — each carry their own colour.

### Training
Three sections, picked at the top of the page: **Plans**, **Treadmill** and
**Strength**.

#### Plans
The plan library. A plan is built once — a name, what kind of session it is, a
target duration, a description and the exercises in it, each with optional
sets, reps, load, rest and a cue — and reordered, edited or deleted from the
same form. Search across plan names, descriptions and exercise names, filter
by type, and sort by name, newest, last used or duration.

**Starting a plan records an ordinary activity**: the session lands in the one
feed and the one weekly chart rather than in a parallel history, and it carries
the plan's id, so each plan shows how many sessions it has produced, when it was
last used and how long they averaged. A plan that lists exercises opens the
session logger below, with its sets ready to confirm; one that only names a
duration opens the quick activity form, because there would be nothing to log. That is the only thing the page claims about use. There is no
adherence percentage and no plan streak, because no record backs one; a plan
that has never been started says exactly that. An activity that merely happens
to share a plan's name is not counted as a use of it.

#### Treadmill
Treadmill sessions read back the way the machine reports them: total time,
distance, and average speed taken over every session together rather than as a
mean of means. Personal records — longest, furthest, fastest average and
steepest — each name the session that set them and when. A record no session
has set is absent rather than shown as a zero, so a library with no distance on
it offers no furthest run. The trend below switches between weeks and months;
a period with nothing in it is drawn empty rather than filled in to make the
line continuous. Sessions can be recorded, edited and deleted here, and they
are ordinary activities, so they also appear in the feed, the weekly chart and
the search.

#### The shipped library

Pulse arrives with **249 movements and 26 plans** rather than two empty
pages, written into the database on the first start. Three rules shape it:

* **It does not claim to be every exercise there is.** There is no such
  list, and a catalogue announcing itself as complete would be the one
  untrue thing in an application that counts everything else honestly. It
  is a broad, ordinary set - what a school gym, a park and a bedroom floor
  actually offer - and the student adds their own beside it.
* **It becomes theirs.** Not held apart as read-only: every entry can be
  renamed, re-grouped, annotated or deleted. Installing again adds only the
  names that are missing, so a movement they renamed stays renamed and a
  movement they deleted stays deleted - including across an update that
  adds new ones.
* **Nothing in it is a prescription.** A plan is a list of movements with
  sets and reps written in, offered as a starting point. None of them is a
  recommendation to train through pain, to train more, or to train at all
  on a given day.

Every plan row points at its catalogue entry rather than merely spelling it
the same way, which is what lets the progression chart follow one movement
across the plans that use it. The automatic install happens only on a
database with no exercises and no plans of its own; after that the library
is a button in the empty state of either section.

#### Strength
A shared catalogue of movements, and what was actually lifted of each. An
exercise is named once — with the group it works, the equipment it needs and a
note — and every plan and every session can then point at that one entry, which
is what makes a movement chartable at all: "Goblet squat" written into two
plans is the same movement only by coincidence of spelling, while a catalogue
entry is that movement, once. The catalogue can be searched, filtered by group
and sorted by name, group, last logged or most logged.

A session is logged set by set: the reps and the weight of each, with a rest
timer beside them. **A set with no weight on it is a bodyweight set, not a
zero-kilogram one**, and that difference survives all the way to the figures —
press-ups contribute sets and reps but no weight moved, and a carry measured in
metres contributes no repetitions. Starting a plan fills the rows in from its
prescription as a starting point; every number stays editable, and a set that
was not done is removed rather than left standing. The session itself is an
ordinary activity, so it appears in the feed, the weekly chart and the search
like any other.

The progression chart plots the heaviest set of each day a movement was
logged, oldest on the left. Only days with a record become points: the line
between them is a reading aid, not a claim about the days in between, and
nothing is interpolated. A movement logged only at bodyweight has no line and
says so rather than drawing a flat one. **Nothing here estimates** — there is
no one-rep-max formula, no projected total and no suggestion to add weight,
because those are models of a body rather than records of one.

Removing a catalogue entry keeps the sets already logged against it — those
happened — and clears only the link; the confirmation says so, naming how many
sets are affected, before anything is removed.

Deleting a plan removes its exercises but keeps the sessions it produced —
those happened — and the confirmation says so before anything is removed.
"No plans yet" and "nothing matches these filters" are different states and
say different things.

### Study
A focus timer that records what the clock actually ran.

**The clock is written down as it runs.** A session's row exists from the
moment it starts and its seconds are saved every fifteen ticks, so a session
Pulse never saw end — the application was quit, the lid closed — is still on
record for the time it did run. The next start-up closes it as *interrupted*
rather than deleting it or rounding it up to the full planned length, and
nothing is invented to fill the gap: Pulse cannot know whether you kept
working.

**Focus is counted, not estimated.** Paused time is not focus; break time is
kept separately so neither can inflate the other; minutes are rounded down. A
session stopped after seven minutes of fifty is recorded as seven minutes of
fifty planned, and the history says "stopped early" in those words.

**Studying earns no experience, and there is no streak.** A system that paid
for hours at a desk would pay most to the student who slept least. After fifty
minutes in a day the page suggests a ten-minute walk — once, as a suggestion —
and never over the top of something in your timetable: if an exam or a lesson
is running, it says so and waits.

#### Exams and deadlines
The timetable describes a normal week; this describes the days that are not
normal. An exam written down here **adds one row of its own** — it never
edits, moves or deletes anything already in the timetable, and nothing is
rearranged around it.

Each one carries a countdown in words ("Tomorrow", "In 3 days", "In 1 week"),
and the revision behind it: focus sessions recorded under that subject,
counted from the day it was entered or four weeks back, whichever is earlier,
so study done before you wrote the exam down still counts and an entry made
months ago is not credited with a whole term. **The only target is the one you
set.** With no target, the time is reported and no target is invented to
compare it against; with one, the page divides what is left by the days
remaining and says, in those words, that it is your target and you can change
it.

A day is heavy because of what is written down for it — the timetabled minutes
and the assessments due — and the page says which numbers it judged on
("6 h timetabled across 4 entries; exam: Physics paper 2"). There is no stress
score and no readiness index. The suggestion for such a day is a twenty-minute
walk, with resting instead named as a perfectly good answer.

### Recovery Center
Four questions a day — energy, sleep, how ready you feel, soreness — each one
to five with a word beside it, plus a note. **Every answer is optional**, and
a check-in with one answer is a check-in.

Three things it deliberately does not do:

- **It does not diagnose.** Nothing here names a condition or reads a rating
  as a symptom. Where soreness is high the wording points at a person who can
  look at it, not at an explanation.
- **It does not score.** There is no combined readiness index, no recovery
  percentage and no traffic light. Four self-reports averaged into one number
  would look medical and mean nothing, so the four are shown as they were
  given. A test asserts the overview carries no such field.
- **It does not instruct.** Suggestions are optional, each names the answer it
  came from ("Because you rated soreness 5 of 5"), rest is always a good
  answer, and nothing ever tells a student to push through anything. Poor
  sleep is answered with an early night, never with training through it;
  feeling ready is explicitly *not* a reason to do more than planned.

Days that were never answered stay blank rather than counting as zero, and
the page says so.

### The week engine
The scheduling engine reads the whole week rather than just the activity
history: the timetable, what is due, how much focus time has been recorded,
and what the student said about today. Every suggestion carries the sentence
that produced it, with real numbers in it.

| Rule | Fires when | Says |
| --- | --- | --- |
| `recovery_checkin` | today's check-in puts energy or sleep low, or soreness high | rest, or something very easy — **and nothing else** |
| `busy_day` | the timetable and what is due make today heavy | a 20 minute walk, resting instead named as fine |
| `before_exam` | something is sat or handed in today or tomorrow | short and easy, after the sitting ends |
| `free_gap` | a long enough unbooked stretch is left today | fill the gap, naming the lessons either side |
| `free_weekend` | a weekend day with nothing timetabled and nothing recorded | something longer, of a kind the student actually does |
| `study_break` | 90 minutes of focus time already recorded today | stand up for 15 minutes |
| `after_school` | the day's last commitment — lesson **or exam** — has an evening after it | after it finishes |
| `recovery` | today is well above this student's own daily average | mobility rather than more |
| `lapsed` | nothing recorded for several days | how many days, and the date |
| `behind_week` | this week is behind the same point of last week | by how much, both totals given |

Two restraints are tested rather than merely intended:

- A check-in that asks for an easy day produces **one** suggestion. Offering
  three more ideas underneath "take it easy" would be arguing with the
  student.
- On a day the timetable has already filled, the rules that push volume
  (`lapsed`, `behind_week`) stay quiet. Telling someone who is at school for
  six hours that they are behind last week is true and useless.

No suggestion is ever placed over a lesson or an examination: a window that
would overlap one is dropped rather than moved, because moving it would mean
guessing at a day only the student can see.

### Analytics
Four sections — Movement, Training, Study and Journey — over 12 weeks or 12
months, drawn with PyQtGraph from stored rows. Three rules shape the whole
page:

- **Every number is counted, never estimated.** A week with nothing in it
  draws as an empty slot rather than being skipped, so a quiet fortnight
  cannot be mistaken for a short one. Nothing is interpolated to make a line
  continuous.
- **Nothing is compared with anybody else.** No percentile, no rank, no
  "average student". The only comparison is with the student's own earlier
  weeks, and the page says which weeks those are.
- **A chart with nothing behind it is not drawn.** Each section with no
  records says so in words instead of showing an empty axis.

Movement carries the trend, four counted figures, the share of recorded
minutes by type (a type never recorded does not appear as a zero slice) and
frequency by weekday. Training carries session history and a progression line
per movement, naming when no weights were logged. Study charts focus time and
says in writing that it earns nothing — no study streak, no points, no target
to fall behind.

**Journey** is the chronological record: activities, training, focus sessions,
achievements, completed quests, journal entries and levels, grouped by month,
newest first. Each entry is dated from the record that produced it and
labelled with where it came from. Category chips and a date filter narrow what
is listed; they never change a figure, and the chips keep saying how many
entries of each kind exist rather than how many survived the filter.

**Records** are personal bests against the student's own history, which is the
only history Pulse has: longest session, furthest distance, busiest week,
longest focus session, total recorded, and the heaviest logged set for each
movement. A movement logged without weights reports its sets rather than
printing 0 kg. Nothing here ranks one student against another, and a record is
reported as something that happened on a day — not as a bar to clear again.

**Report** is the week, assembled rather than calculated: activities
completed, total duration, what was chosen most, a day-by-day table that
prints the blank days too, study sessions, quests completed, achievements
earned, and the student's own journal highlights. A section with nothing in it
says so; Pulse never writes a highlight for you. Any week can be exported as
CSV or as a PDF rendered by Qt itself — both say exactly what the screen says,
and both are written where you choose.

### Your data

Settings carries the data controls, and they follow three rules.

Nothing is written anywhere you did not choose: a backup is a plain JSON file
holding every record in the database, readable by you, and it never leaves the
computer.

Nothing is replaced without a copy of what was there: restoring writes a
safety backup of the current records first and names the file afterwards, and
the whole restore runs in one transaction — if any part fails the database is
left exactly as it was.

Nothing is dropped in silence: a file that is not a Pulse backup is refused
with the reason, a backup from a newer build is refused rather than half read,
and a table or column the file holds that this build does not is named in the
confirmation before you agree to anything. Any table can also be exported as
CSV, exactly as its rows are stored.

**Deleting is a control, not an accident.** *Delete my records* removes
everything recorded and keeps the student's name and preferences; *Delete
everything* takes those too and leaves the database as it was on a first
start. Both count what will go, say so in the question, write a full backup
to `%LOCALAPPDATA%\Pulse\backups\` first and name the file afterwards, and
run as one transaction with foreign keys deferred, so the deletion happens
completely or not at all. The schema is left intact: Pulse still works, and
the deletion can be undone from *Restore from a backup* - the only copy that
exists, because there is nowhere else anything is kept.

### Journal
The one place in Pulse where the records are prose rather than numbers, and
the rules follow from that: **nothing is ever written on the student's
behalf.** No generated entry, no automatic summary posing as a reflection, no
mood inferred from the day's training.

Entries carry an optional title, an optional mood in words (Rough → Brilliant),
custom tags, and an optional link to something recorded that day — "after a
run" — so a reflection can point at the session it is about. Deleting that
activity clears the link and **keeps the writing**: the reflection was the
point, and dropping it to tidy a row would be the application deciding what
the student meant.

Tags live in their own table rather than in a comma-separated column, so
filtering by `hill` cannot pull back `hills`. They are tidied before storage
(`#Hills `, `hills`, `LONG RUN` → `hills`, `long run`) so one tag does not
quietly become three. Deleting an entry takes its tags with it rather than
leaving a filter that finds nothing.

Editing keeps the original date and marks the entry as edited; it never
silently rewrites history. A milestone is simply an entry marked as one —
there is no separate milestone table, because a milestone nobody wrote
anything about would be a date with no meaning attached.

Search covers titles, bodies and tags; the period control, the tag chips and
the milestone filter stack, and "nothing written yet" and "nothing matches
those filters" are different states that say different things.

### Achievements
Experience points, the level they add up to, and the day each level arrived.

**Experience describes records, not effort.** Every award points at something
in the database — a session, a week of sessions — and the page reconciles the
ledger against those records rather than firing on a button press. A database
recorded before any of this existed therefore arrives with the experience it
earned the first time the page is opened; an edited session is re-valued, and
a deleted one takes its points with it. The same award cannot be collected
twice: the rule and what it was granted for are unique in the schema, not
merely checked in code.

**The rules are stated, not inferred.** The page prints the whole rule book —
20 XP for recording a session, 1 XP per five minutes up to an hour, 15 for
following one of your own plans, 40 the first time you record a kind of
activity, 25 for a week with movement on three separate days — beside what
each has actually paid out so far. There is no hidden multiplier and no bonus
you could only find by accident.

**More is not better.** A day's sessions are worth at most 60 XP together;
past that a session is still recorded in full, it simply stops being worth
points. Nothing rewards training longer, training while hurt, or skipping a
rest day, and a day off costs nothing — experience never decays. The two
awards outside the cap are the ones a longer day cannot buy: trying a kind of
activity for the first time, and a consistent week.

A level is arithmetic on awards that can each be read back: the first step
costs 150 XP and each step after costs 50 more than the one before. The day a
level was first reached is recorded once, dated by the day the total crossed
the mark rather than the day the ledger happened to be read, and it stays on
record even if a session is deleted later — the experience goes, the day
happened.

#### The collection
Sixteen achievements across movement, consistency, training, recovery,
reflection and progress. **Each one is a rule over the records, not a flag
somebody can set**: there is no method anywhere that unlocks an achievement by
hand, and the catalogue lives in code while the database keeps the one thing
code cannot — whether the records have met the rule, and on what day.

A locked card shows its rule and how far your records have got towards it
("3 of 5 kinds"), because a goal that cannot be aimed at is a surprise rather
than a goal. An earned card carries the day it was earned, taken from the
record that completed it rather than from the day Pulse happened to look — so
a database recorded before the collection existed is dated honestly.

**Nothing here rewards not resting.** There is no streak, no seven-days-in-a-
row and no badge for the longest session: a week counts as consistent at three
days out of seven, and the catalogue stops at five. An achievement already
earned stays earned if the sessions behind it are later deleted — the
experience goes with them, the day happened.

#### Personal quests
Challenges the student chooses. Pulse suggests a few — three sessions this
week, try something you have never recorded, a study break on three days, play
a sport, three mobility sessions, an easy hour — and each suggestion carries
**Accept** and **Not for me** with the same weight. Turning one down is a
decision, not a snooze: it keeps its row and is never offered again. You can
also write your own, in your words, counted however you choose, with or
without a deadline, and change it afterwards.

**A quest counts from the day you take it on**, not from your back catalogue:
a window opens on acceptance and closes on its last day, so finishing one
means something. Sessions, minutes, separate days and kinds never recorded
before are all counted from the records; anything Pulse cannot honestly count
— "play a recreational sport with the club" — is a manual quest, where you
mark the step off yourself with the day and a note, and that record is the
progress. The form says which of the two it will be before you take it on.

**A window that runs out is not a failure.** The quest moves to "Ran out of
time" with what you did do, nothing is deducted, nothing is scored, and one
click takes it on again from today. Finishing one pays its experience exactly
once, under its own name in the ledger.

### Forms and dialogs
Custom frameless dialogs rather than Qt's defaults: a header, the fields, and
a footer whose primary button is the default. Validation is shown on the field
that is wrong, in words. The distance box only appears for activity types that
can have a distance, so a strength session can never be stored carrying
kilometres, and the incline box only for a treadmill, so a walk outdoors can
never be stored carrying a gradient it never had. A clash in the timetable is reported after saving rather than
blocking it, because timetables genuinely overlap.

### Design system
* One theme — **Citrus**: paper-white cards on a warm off-white canvas,
  near-black type, and a single lime that does the pointing. It is spent on
  the button you are meant to press, the bar for this week, the row you are
  on; everything else is black, white and the grey between, which is what
  lets the lime mean something when it turns up.
* Two accent roles, because they are not interchangeable: `accent` is the
  fill, bright enough to carry black text, and `accent_ink` is the accent as
  writing, dark enough to read on white. A link painted in the fill colour
  would be invisible, which is how neon palettes usually go wrong.
* Two densities — Comfortable and Compact — that rescale spacing and type.
* Colour, spacing, radius and type tokens in `pulse/ui/theme/tokens.py`; the
  Qt stylesheet is generated from them, so no component hard-codes a colour.
* A 58-icon Lucide-style SVG set, recoloured per theme at the display's pixel
  ratio. No emoji is used as an icon anywhere.
* The stylesheet is split by concern — `base`, `navigation`, `surfaces`,
  `controls`, `data_display`, `forms`, `dialogs` — under
  `pulse/ui/theme/qss/`, rather than living in one sheet.
* Reusable components: cards, stat tiles, list rows, icon tiles, badges,
  chips, segmented controls, icon buttons, a search field, a profile control,
  activity rows, plan cards, exercise rows, suggestion cards, a day timeline,
  the week calendar, section and page headers, empty states, a progress meter,
  a responsive grid, a wrapping flow row and the weekly chart.

### Data layer
* SQLite with WAL, enforced foreign keys and explicit transaction boundaries;
  nested transactions become savepoints.
* Schema versioning in `user_version`, plus an auditable `schema_migrations`
  history. Migrations run in order, each in its own transaction, and a failure
  leaves the database on its previous version.
* Pydantic models for `UserProfile`, `SchoolSchedule`, `Activity`, `Workout`,
  `WorkoutExercise`, `Exercise`, `ExerciseSet`, `Achievement`, `XPEvent`,
  `LevelMilestone`, `JournalEntry` and `UserSettings`, so an invalid record can
  reach neither the database nor the interface.
* A repository per table, returning validated models; the UI writes no SQL.
* Services sit between the two and hold the logic that is not about pixels:
  the feed and its filters, the week layout and its free gaps, the plan
  library and the use its plans have had, the treadmill's totals and records,
  the exercise catalogue and what has been lifted of each, the recommendation
  rules, and search. They import no Qt, which is why they can be tested directly.
* A session recorded from a plan carries that plan's id, which is how use is
  counted; deleting a plan clears the link rather than deleting the session.
* Logged sets hang off the activity they happened in and cascade with it, and
  they keep the movement's name beside the catalogue link, so removing a
  catalogue entry clears the link without erasing the record of having done it.
* An activity and its sets are written in one transaction: either the session
  lands whole or it does not land at all.
* The experience ledger is a projection of the records, kept in storage: an
  award names the rule that granted it and what it was granted for, that pair
  is unique, and an award made for a session is deleted with the session.
* The achievement catalogue is defined in code and written onto the rows on
  start-up; the rows keep the unlock and the day it was earned. A row from an
  older build whose rule is gone is left alone rather than deleted, and is not
  counted in a total no card adds up to.
* A quest row records what happened to it as well as what it asks: offered,
  accepted, finished or turned down, each with its date. A suggestion can
  exist only once, enforced by a unique index rather than by a check in code,
  which is what makes "not for me" final. Steps recorded against a manual
  quest are deleted with it.

### Settings
Appearance (theme, density), preferences (display name, start page, week
start, confirm-on-exit), live database facts (path, schema version, migrations
applied, file size, record count) and build information. Every control writes
to the database immediately or on an explicit Save — nothing on the page is
decorative.

### Error handling
Centralised rotating log file, a typed error hierarchy, SQLite errors wrapped
at the data-layer boundary, a start-up failure reported in a dialog with the
log path instead of a half-built window, an excepthook that records anything
unexpected, and an ordered shutdown that saves window state and closes the
database.

---

## Project structure

```
pulse/
├── main.py                     CLI entry point and flags
├── __main__.py                 python -m pulse
├── app.py                      start-up sequence, event loop, shutdown
├── config/
│   ├── constants.py            names, versions, sizes
│   ├── paths.py                data directory, database and log locations
│   └── app_config.py           immutable start-up configuration
├── core/
│   ├── errors.py               typed error hierarchy
│   ├── logging_setup.py        rotating log file and excepthook
│   └── datetime_utils.py       date, time and duration helpers
├── data/
│   ├── database.py             connection, pragmas, transactions, queries
│   ├── migrations.py           schema versioning and the migration runner
│   ├── models.py               validated records
│   ├── context.py              the data context: connection + repositories
│   ├── demo_data.py            development-only sample records
│   └── repositories/           one repository per table
├── services/
│   ├── registry.py             one frozen handle on every service
│   ├── catalog.py              activity types and schedule categories
│   ├── dashboard_service.py    builds the Command Center snapshot
│   ├── activity_service.py     the feed, its filters and its summaries
│   ├── schedule_service.py     the week, overlap layout and free gaps
│   ├── training_service.py     the plan library and the use plans have had
│   ├── treadmill_service.py    treadmill totals, records and trends
│   ├── strength_service.py     exercise catalogue, logged sets, progression
│   ├── xp_service.py           the experience rules, the ledger and levels
│   ├── achievement_service.py  the achievement catalogue and its unlocking
│   ├── quest_service.py        personal quests: suggesting, counting, finishing
│   ├── study_service.py        focus sessions, the daily summary and the one nudge
│   ├── exam_service.py         exams, deadlines, revision and the heavy days
│   ├── recovery_service.py     the daily check-in, read back without a score
│   ├── journal_service.py      entries, tags, milestones and finding them again
│   ├── analytics_service.py    the trends, distribution and progressions charted
│   ├── journey_service.py      the chronological record, and personal bests
│   ├── report_service.py       the weekly report, and its CSV
│   ├── backup_service.py       JSON backup, safe restore, deletion, CSV export
│   ├── recommendation_service.py  the rules behind suggested activities
│   ├── search_service.py       header search over the records that exist
│   └── settings_service.py     typed, validated preferences
├── ui/
│   ├── main_window.py          frameless shell, page stack, shortcuts
│   ├── navigation.py           the page model that drives the whole shell
│   ├── theme/                  tokens, palettes, icons, manager
│   │   └── qss/                the stylesheet, split by concern
│   ├── widgets/                reusable components
│   ├── dialogs/                custom dialogs, form fields, confirmation
│   └── pages/                  Command Center, Activity, My Schedule,
│                               Training, Achievements, modules, Settings
│   └── export/                 PDF and text file writing
└── assets/
    ├── icons/                  SVG icon set and brand mark
    └── pulse.ico               the Windows application icon, built from it

docs/
├── installation.md             installing, building, where things are kept
└── user-guide.md               using Pulse, page by page
tools/
├── build_windows.py            icon, version resource, PyInstaller
└── make_icon.py                renders pulse.ico from the brand mark
tests/                          automated tests (pytest)
pulse.spec                      the PyInstaller build
requirements.txt
pyproject.toml
run_pulse.bat
```

Roughly 30,928 lines of Python across 147 modules, plus 13,136 lines of
tests in 36 files.

### The Microsoft Store build

```powershell
python tools/fetch_sdk_tools.py     # once: makeappx, without installing the SDK
python tools/build_msix.py --pack
```

`packaging/` holds the MSIX manifest and the 41 tile images Windows asks for
(`tools/make_store_assets.py` renders them from the brand mark). The build
fills the manifest in from `pulse/config/constants.py` and the identity
Partner Center issues, lays the application and the images out in
`dist/msix`, and packs that into **`dist/PULSE-1.0.0.msix`, 72 MB, 428
files** - which is what it did here, with `makeappx` validating the manifest
on the way through.

`fetch_sdk_tools.py` exists because the SDK installer wants administrator
rights that a school laptop often will not give. It takes `makeappx.exe` and
`signtool.exe` from Microsoft's own build-tools package (21 MB), checks each
one's Authenticode signature and throws the lot away if any is not
Microsoft's, and unpacks them into `.sdk` - nothing installed, nothing
elevated, nothing on PATH.

The package needs no signing from you: Partner Center signs it at
submission. **Nothing has been submitted**, and the identity in the package
is still a placeholder until `packaging/store-identity.json` exists.
[docs/microsoft-store.md](docs/microsoft-store.md) carries the rest,
including the one-off registration fee and the fact that a Store install
cannot see the records of a plain install (a backup and a restore carry them
across).

---

## macOS

Pulse is a Qt application and runs on macOS as well as Windows, and the
repository carries what a Mac build needs: `pulse-macos.spec` (a PyInstaller
`.app` bundle with its `Info.plist`), `packaging/macos/` (the App Store
sandbox entitlements), `tools/make_icns.py` (the `.icns` icon, written from
the same brand mark) and `tools/build_macos.py`.

```bash
python3 tools/build_macos.py          # dist/PULSE.app
python3 tools/build_macos.py --sign   # signed, and wrapped as a .pkg to upload
```

The database goes to `~/Library/Application Support/Pulse`, which inside the
App Store sandbox is the application's own container - so the same code
lands in the right place either way. The entitlements ask for the sandbox
and for read and write access to files the person picks in a save panel, and
nothing else: with no network entitlement, macOS itself enforces that
nothing leaves the computer.

**None of it has been built or run on a Mac.** It was written on Windows and
is correct by construction, not by having been executed; the first build on
a real Mac is where that gets proven.
[docs/mac-app-store.md](docs/mac-app-store.md) carries the submission path
and what it costs - a Mac, 99 USD a year, and an adult to enrol if you are
under 18. The iOS App Store is not possible with this code: PySide6 does not
run on iPhone or iPad.

---

## Privacy

Pulse is built for school students, so the privacy properties are
architectural rather than promised. **This section changed when accounts were
added**, and the honest version is below; `docs/privacy.md` is the long form,
with the file and function names so each claim can be checked against the code.

**Without an account, a fresh install talks to nothing.** No licence check, no
update check, no analytics endpoint. It opens no connection at all until a
student either signs in or agrees to usage reports, and if they do neither it
never opens one. That used to be guaranteed by there being no network code;
now it is guaranteed by `tests/test_no_network_until_asked.py`, which replaces
the socket constructor with one that raises, builds the whole interface, opens
every page, and fails if anything tried to connect.

* **An account is optional and does one thing.** It keeps a copy of a
  student's records on a Pulse server so they can sign in on another computer
  and find their work. Pulse does not need one, nothing is gated behind one,
  and signing out never removes anything from the computer.
* **Syncing and reporting run on a timer** - about eight seconds after start,
  then roughly every fifteen minutes - rather than only when a button is
  pressed. On a computer that has never been pointed at a server the timer
  finds nothing to do and opens no connection.
* **There is no default server and no Pulse-operated one.** The address is
  typed in by the student, Pulse only ever talks to that one, and if nobody has
  typed one there is nowhere for anything to go.
* **Accounts are refused under 13**, and between 13 and 15 an account does
  nothing until a parent or guardian follows an emailed link. Only the birth
  *year* is asked for, never a full date, and age is worked out erring young.
* **Preferences are not synced.** The window position and the chosen theme
  belong to the computer, not the student.
* **Usage reports collect nothing before the student has been told**, nothing
  when switched off, and no field that could hold writing is ever declared -
  a test asserts no event declares `notes`, `title`, `text`, `body`,
  `message`, `name` or `email`. An install is sixteen random hex characters,
  replaceable from Settings, and never the hostname or the username.
* **Nothing is shared between students.** No published schedule, no
  leaderboard, and nothing anywhere compares one student with another.
* **Nothing is collected that is not used.** Every stored field is something
  the student entered to make a feature work. (The `user_profiles` table
  carries `grade_level` and `birth_year` columns from the first migration
  that no part of the application reads or writes; the migration chain is
  append-only, so they stay in the schema and stay empty.)
* **Exports go where you choose**, as files you can read, and deleting is a
  control you drive - see *Your data* above.
* **Notifications are not implemented**, so nothing is pushed at a student
  and there is no permission for anything to ask for.

What Pulse cannot promise: it cannot protect a student from whoever
administers their computer, or from whoever runs the server they sign in to -
anyone with that server's database can read every synced record on it,
journal entries included. Refresh tokens sit in the local database in plain
text, which is the same boundary as the records already in that file. Nothing
is encrypted at rest, on either side.

---

## Performance

Measured on a four-year sample history - 2,111 activities, 588 focus
sessions, 146 journal entries - on an ordinary laptop:

| | Before Phase 7 | Now |
| --- | --- | --- |
| Build the window | 5.6 s | 0.63 s |
| Open the Activity page | 8.3 s | 1.2 s |
| Return to a page nothing was written to | ~1.7 s | ~0.38 s |

Three changes did it, and each is a rule worth keeping:

* **Pages are built when they are first asked for**, not all ten at start-up.
* **A long feed is drawn a page at a time** - 40 rows, then *Show more*,
  capped at 400 with the filters pointed to. Every row is two dozen widgets,
  and nobody reads a thousand of them.
* **A page is not redrawn when nothing has been written.** The database
  counts the statements that change it; a page records the count it drew from
  and skips the re-read if it has not moved (the day is checked too, so
  "Today" cannot go stale overnight). The Achievements page is the exception
  and always re-reads: opening it is what reviews the records.

Alongside those: the wrapping row caches its height per width instead of
re-measuring on every one of tens of thousands of layout calls, category
chips are styled from the application stylesheet rather than carrying one
each, and the journey view reads the activity table once instead of once per
session.

---

## Accounts and syncing

Optional, off by default, and documented separately because running the server
side is a commitment rather than a setup step.

* **[docs/account-server.md](docs/account-server.md)** - what the server holds,
  how to run it, and what you take on by running one for other people's
  children.
* **[docs/privacy.md](docs/privacy.md)** - what Pulse holds and where, with the
  file and function names so each claim can be checked against the code.
* **[docs/deploying.md](docs/deploying.md)** - putting the server somewhere, and
  the thing that decides everything: most free hosting tiers no longer give you
  a disk that survives a redeploy, and a SQLite database on one of those is not
  storage.
* **[docs/phone.md](docs/phone.md)** - the web page the server hands out at
  `/app`. It reads what has been synced and adds an activity or a journal
  entry; everything else is on the desktop. There is no PULSE app for a phone
  and this is not one.

To try it on your own machine:

```powershell
python -m pip install -r server/requirements.txt
```

```powershell
$env:PULSE_DEV_MODE = '1'; python -m pulse_server --port 8042
```

Then **Settings → Your account → Create an account**, with
`http://127.0.0.1:8042` as the address. Development mode writes the
confirmation and guardian-consent emails to the log instead of sending them,
and `/dev/links` lists them so the whole flow can be walked through without an
email account.

---

## Known limitations

Stated plainly, because a build that hides these is not finished:

* **The executable is not code-signed.** Windows SmartScreen will warn the
  first time it is run. Signing needs a certificate this project does not
  have.
* **There is no installer.** Distribution is the `PULSE` folder; it is copied,
  pinned and deleted by hand.
* **`synchronous = NORMAL` with write-ahead logging.** A power cut during a
  write can lose the last transaction or two. It cannot corrupt the database,
  and nothing silently discards what was committed.
* **Pulse opens one database at a time and does not watch it.** Two copies of
  Pulse started on the same file would each work from what they read.
* **No notifications, no reminders, no hardware integration.** No wearable,
  no heart-rate monitor, no step count: every figure comes from something the
  student typed.
* **The Analytics page's charts are redrawn whole on a filter change.** On the
  four-year sample that is about 0.4 s; on a normal history it is not
  noticeable.
* **The weekly report PDF is rendered by Qt**, so it carries the fonts
  installed on the machine; it is a plain document rather than a designed one.
* **English only**, and dates are written in the United Kingdom style.
* **Pulse has never been run on macOS.** The macOS build files exist and the
  code paths are there, but nothing has been built or tested on a Mac.
* **The window needs 860x560.** That is measured, not hoped: at 860 every
  page lays out without cutting anything off, and the layout sweep runs at
  exactly that width. Below it the dashboard, the recovery check-in and the
  rule book overflow. On a display smaller than that the window is fitted to
  the screen anyway - a window that cannot be closed is the worse fault -
  and those three pages will cut off at the right.
* **Nothing has been deployed.** The Dockerfile, the Fly.io, Render and
  Docker Compose configurations and the two GitHub workflows are written and
  parse, the server runs with container-style environment variables, its 200
  tests pass under the exact command the deploy workflow runs, and the
  deployment checker has been run against both a development and a
  production-mode server. But no image has ever been built - there is no
  Docker on the machine this was written on, and Windows Smart App Control
  blocks flyctl from running there - and nothing has touched a real host.
* **Accounts and syncing have never run against a server on the open
  internet.** The server is tested end to end - 340 tests, plus the whole flow
  driven over real HTTP against `python -m pulse_server` on a laptop - but
  nothing has been deployed, no email has been sent through a real SMTP
  provider, and no guardian has ever clicked a consent link in a real inbox.
  Until somebody runs one, treat accounts as working-but-unproven.
* **Nobody is running a Pulse server.** There is no default address, no
  hosted instance, and no plan for one in this repository. Accounts do nothing
  until somebody follows `docs/account-server.md` and stands one up, which is
  a commitment to holding children's data, not a deployment step.
* **Syncing and reporting have never run against a server on the open
  internet.** They work end to end against `python -m pulse_server` on a
  laptop, including the timer that drives them, but no email has been sent
  through a real provider and no guardian has clicked a consent link in a real
  inbox.
* **A record from a newer Pulse is left on the server, not shown.** The schema
  constrains `intensity` to three values but does not constrain
  `activity_type`, so SQLite accepts any string there while the model refuses
  to read one it does not recognise. Syncing writes rows straight from a
  payload, so a newer Pulse adding an activity type would once have put a row
  in the table that no screen could draw. Arriving records are now checked
  against the model that reads them before anything is stored, and one that
  does not pass is left on the server and reported - "1 record was left on the
  server because this version of PULSE cannot read it yet." That is the honest
  outcome rather than the crash, but it is still a record the student cannot
  see here until Pulse is updated, and the column itself is still unconstrained.
* **Syncing resolves conflicts by taking the later edit.** The value that lost
  is kept on the server in `sync_conflicts` rather than discarded, and
  **Settings -> Your account -> Earlier versions kept on the server** lists
  them: what kind of record, which computer wrote it, when, and what it said.
  The list is read-only. Putting an earlier value back is a second edit, and
  the student makes it themselves on the screen that owns the record, where
  they can see what it would replace. A sync that replaced something now says
  so: the push answers with how many of its writes displaced another
  computer's value, a sync the student asked for reports it in the status
  line, and one that ran on the timer raises a notice in the header that opens
  the list. Two things are still missing. The notice says how many, not
  *which*: the losing values are on the server, and naming them would mean
  fetching them to draw a notice. And it covers only the case where this
  computer's edit won - an edit of *theirs* that lost, because another
  computer got a newer one in first, is still reported on a sync they asked
  for and nowhere else. That one cannot simply be counted the same way: the
  record stays unsent and is refused again on every later sync, so a running
  total would climb for ever off a single stuck record.
* **A record whose parent has not arrived waits.** Pulling a logged set before
  its activity leaves the set unapplied rather than attached to whatever row
  holds that id locally. Records skipped this way are retried once every page
  has been pulled, so a parent that arrives on a later page still brings its
  children in during the same sync; only one whose parent is not on the server
  at all is reported as waiting, and it lands when the parent does.
* **Refresh tokens are stored in the local database in plain text.** Anyone
  who can read the database file can use the account until the token is
  revoked. That is the same boundary as the records already in that file, so
  an OS keychain would be protecting the key to an open door - but it is a
  real limitation, not a non-issue.
* **The usage-report rate limiter is in-process.** It stops one machine
  hammering the endpoint; it does not survive running more than one server
  worker, and the deployment guide says where the limit belongs instead.
* **No automated test drives the packaged executable's window.** The twelve
  acceptance checks run against the same code the executable is built from;
  the executable itself was verified by hand - it starts, creates and migrates
  its database, reports `integrity: ok`, and keeps nothing writable in its own
  folder.

---

## Tests

```powershell
python -m pytest
```

1,606 tests, all passing. The command runs both suites: the application's
tests under `tests/` and the account server's under `server/tests/`. They
cover:

| Area | File |
| --- | --- |
| Configuration, paths, bundled assets | `test_config.py` |
| Connection, pragmas, transactions, rollback, error wrapping | `test_database.py` |
| Schema version, migration chains, failure handling | `test_migrations.py` |
| Model validation rules | `test_models.py` |
| Every repository: CRUD, aggregates, edge cases | `test_repositories.py` |
| Preference defaults, validation, persistence across restart | `test_settings_service.py` |
| Dashboard snapshot, streaks, week handling, empty database | `test_dashboard_service.py` |
| Tokens, themes, stylesheet generation, navigation model | `test_design_system.py` |
| Date, time and duration helpers | `test_datetime_utils.py` |
| Window, navigation, settings round-trips, CLI | `test_application.py` |
| Wrapping, clipping and grid reflow from 720 to 1440px; the sidebar collapsing to a rail; a window that never opens larger than the screen | `test_layout.py` |
| Feed filters, week layout, free gaps, recommendations, search | `test_services.py` |
| Feed page, dialogs and validation, calendar clicks, transitions | `test_interface_redesign.py` |
| Plan library, filters, usage counted from activities, atomic saves | `test_training_service.py` |
| Treadmill totals, personal records, weekly and monthly trends | `test_treadmill_service.py` |
| Exercise catalogue, logged sets, progression, atomic session writes | `test_strength_service.py` |
| Training page, its three sections, plan, exercise and session forms, treadmill records, the strength lab | `test_training_interface.py` |
| Experience rules, the daily cap, levels and their dates, re-valuing and revoking, duplicate rewards, persistence | `test_xp_service.py` |
| Achievement rules, unlocking once, dating from the records, shelves and filters, persistence | `test_achievement_service.py` |
| Quests: suggesting without repeating, windows, every metric, finishing once, running out, persistence | `test_quest_service.py` |
| Study: the clock written as it runs, interrupted sessions, paused time, the daily summary, no XP for studying | `test_study_service.py` |
| Study page: starting, pausing, the break, ending early, closing the window mid-session, the exams section | `test_study_interface.py` |
| Exams: countdowns, revision windows, targets the student set, heavy days, the timetable left untouched | `test_exam_service.py` |
| Check-ins: storing, correcting, clearing an answer, no combined score, no instruction to push through | `test_recovery_service.py` |
| The week engine: each rule, the exclusive rest day, the quiet volume rules, nothing over a lesson or an exam | `test_week_engine.py` |
| Analytics: empty periods kept, window edges, distribution and frequency, milestone sources | `test_analytics_service.py` |
| Journey: provenance of every entry, category and date filtering, records with no ranking | `test_journey_service.py` |
| Weekly report: week boundaries, empty sections saying so, the CSV of an empty week | `test_report_service.py` |
| Backup and restore: the safety copy, refusals, losses named, a failed restore rolling back | `test_backup_service.py` |
| Analytics page: each section, the empty states, the grain switch, clicking a period | `test_analytics_interface.py` |
| Journal: tag tidying, tag-exact filtering, edits that keep the date, deletes that take the tags | `test_journal_service.py` |
| Journal page: writing, editing, milestones, the delete confirmation, every filter | `test_journal_interface.py` |
| Recovery page: the form, what comes back into it, what it says and what it refuses to say | `test_recovery_interface.py` |
| Achievements page: the level card, the rule book, the collection and its filters, the quest board, accepting and declining, marking a step | `test_achievements_interface.py` |
| Every dialog: modal, cancellable, never taller than the screen, scrolling rather than hiding its buttons, refusing an empty form in words | `test_dialogs.py` |
| The header's notice area: nothing to show when nothing happened, counting a second background sync's replaced values onto the first, going away once read | `test_notice_area.py` |
| The Store package: the manifest's identity and version, every image it names, the one capability it asks for, identities the Store would refuse | `test_packaging.py` |
| Chart scales: round steps, the tallest bar under the top line, no fractional minutes, a weight axis that does not start at zero | `test_chart_axis.py` |
| The shipped library: no movement listed twice, every plan step naming a real one, installing twice adding nothing, a renamed movement surviving and a deleted one staying deleted | `test_library.py` |

The suite forces Qt's `offscreen` platform, so it runs with no display.

---

## Extending it in the next phase

* **A new page** — add a `PageSpec` to `pulse/ui/navigation.py` and a page
  class; the sidebar, header, page stack and start-page setting pick it up.
* **A schema change** — append one `Migration` to `MIGRATIONS`. Never edit an
  existing one; that is what keeps installed databases upgradeable.
* **A new record type** — add the model, a repository, and expose it on
  `DataContext`.
* **A visual change** — edit the tokens or add a palette; no component holds a
  colour of its own.

## Licence

[MIT](LICENSE). Use it, change it, learn from it; it comes with no warranty.

The bundled dependencies keep their own licences: PySide6 (LGPL v3),
Pydantic (MIT) and PyQtGraph (MIT). A packaged build ships the Qt libraries
unmodified and dynamically linked, which is what the LGPL asks of it.
