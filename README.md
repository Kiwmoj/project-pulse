# PULSE

**Fitness, movement and productivity for students — on the Windows desktop.**

This build carries the application shell and design system, the local
database, and four working modules: the **Command Center** dashboard, the
**Activity** feed, **My Schedule**, the weekly calendar, and **Training**, the
plan library. Achievements, Analytics and Journal are scheduled for later
phases and are represented here by honest empty states rather than placeholder
controls.

Pulse runs entirely on the machine it is installed on. It opens no network
connections and every record stays in a local SQLite file.

---

## Running it on Windows 10 / 11

### Quickest route

Double-click **`run_pulse.bat`**. On first run it creates a `.venv`, installs
the dependencies and starts the application; afterwards it just starts it.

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
* Persistent sidebar navigation across eight pages, with `Ctrl+1`…`Ctrl+8`
  shortcuts, `F5` to reload the current page and `Ctrl+K` for search. Pages
  fade in over 130 ms; the incoming page is interactive throughout.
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
Two sections, picked at the top of the page: **Plans** and **Treadmill**.

#### Plans
The plan library. A plan is built once — a name, what kind of session it is, a
target duration, a description and the exercises in it, each with optional
sets, reps, load, rest and a cue — and reordered, edited or deleted from the
same form. Search across plan names, descriptions and exercise names, filter
by type, and sort by name, newest, last used or duration.

**Starting a plan records an ordinary activity**, through the same form the
Activity page uses: the session lands in the one feed and the one weekly chart
rather than in a parallel history, and it carries the plan's id, so each plan
shows how many sessions it has produced, when it was last used and how long
they averaged. That is the only thing the page claims about use. There is no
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

Deleting a plan removes its exercises but keeps the sessions it produced —
those happened — and the confirmation says so before anything is removed.
"No plans yet" and "nothing matches these filters" are different states and
say different things.

### Forms and dialogs
Custom frameless dialogs rather than Qt's defaults: a header, the fields, and
a footer whose primary button is the default. Validation is shown on the field
that is wrong, in words. The distance box only appears for activity types that
can have a distance, so a strength session can never be stored carrying
kilometres, and the incline box only for a treadmill, so a walk outdoors can
never be stored carrying a gradient it never had. A clash in the timetable is reported after saving rather than
blocking it, because timetables genuinely overlap.

### Design system
* Three themes — **Graphite** (deep graphite with electric blue, the signature
  look), **Obsidian** (near-black, for night work) and **Daylight** (light).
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
  `WorkoutExercise`, `Achievement`, `JournalEntry` and `UserSettings`, so an
  invalid record can reach neither the database nor the interface.
* A repository per table, returning validated models; the UI writes no SQL.
* Services sit between the two and hold the logic that is not about pixels:
  the feed and its filters, the week layout and its free gaps, the plan
  library and the use its plans have had, the recommendation rules, and
  search. They import no Qt, which is why they can be tested directly.
* A session recorded from a plan carries that plan's id, which is how use is
  counted; deleting a plan clears the link rather than deleting the session.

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
│                               Training, modules, Settings
└── assets/icons/               SVG icon set and brand mark

tests/                          automated tests (pytest)
requirements.txt
pyproject.toml
run_pulse.bat
```

Roughly 14,300 lines of Python across 104 modules, plus 3,600 lines of tests
in 16 test modules.

---

## Tests

```powershell
python -m pytest
```

390 tests, all passing, covering:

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
| Wrapping, clipping and grid reflow at 1024-1440px; every page against real records in all three themes | `test_layout.py` |
| Feed filters, week layout, free gaps, recommendations, search | `test_services.py` |
| Feed page, dialogs and validation, calendar clicks, transitions | `test_interface_redesign.py` |
| Plan library, filters, usage counted from activities, atomic saves | `test_training_service.py` |
| Treadmill totals, personal records, weekly and monthly trends | `test_treadmill_service.py` |
| Training page, its two sections, plan and exercise forms, treadmill records | `test_training_interface.py` |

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

Not yet determined — this is an internal foundation build.
