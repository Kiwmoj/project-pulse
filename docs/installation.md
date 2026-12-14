# Installing PULSE on Windows

Pulse is a desktop application for Windows 10 and 11. It runs entirely on the
computer it is installed on: it opens no network connections, it has no
account to create, and every record is written to one file in your own user
folder.

There are two ways to install it. Use the first if you were given a build;
use the second if you have the source.

---

## 1. From a build (`PULSE` folder)

1. Copy the whole **`PULSE`** folder somewhere you will keep it, for example
   `C:\Users\<you>\Programs\PULSE`. Keep the folder together: `PULSE.exe`
   needs the files beside it.
2. Double-click **`PULSE.exe`**.
3. Windows may show "Windows protected your PC" the first time, because the
   build is not signed with a commercial certificate. Choose **More info**,
   then **Run anyway**, if you trust where the folder came from.
4. Pulse opens on the Command Center. There is nothing to sign in to.

To put it on the Start menu or the task bar, right-click `PULSE.exe` and
choose **Pin to Start** or **Pin to taskbar**. To make a desktop shortcut,
right-click it and choose **Show more options → Send to → Desktop**.

**Your records are not kept in that folder.** They go to
`%LOCALAPPDATA%\Pulse\pulse.db`, so you can replace the program folder with a
newer build and everything you have recorded is still there.

To uninstall, delete the folder. To remove your records as well, delete
`%LOCALAPPDATA%\Pulse` - or, before you uninstall, open
**Settings → Your data** and use **Delete everything**, which writes a backup
first and tells you where it put it.

---

## 2. From the source

Requires **Python 3.11 or newer**.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pulse
```

Or double-click **`run_pulse.bat`**, which does all of that the first time and
simply starts Pulse afterwards.

### Building the Windows application yourself

```powershell
python -m pip install pyinstaller
python tools/build_windows.py
```

This renders the icon, writes the version resource and runs PyInstaller over
`pulse.spec`. The result is `dist\PULSE\PULSE.exe` with its libraries beside
it - about 170 MB, most of it the Qt libraries the interface is drawn with.

---

## Where everything is kept

| | |
| --- | --- |
| Database | `%LOCALAPPDATA%\Pulse\pulse.db` |
| Log file | `%LOCALAPPDATA%\Pulse\logs\pulse.log` |
| Backups Pulse writes before a restore or a deletion | `%LOCALAPPDATA%\Pulse\backups\` |

Both of the first two paths are shown on the Settings page. Setting the
`PULSE_DATA_DIR` environment variable moves all of it somewhere else, which
is how Pulse can be run from a memory stick.

---

## If Pulse will not start

Pulse says what went wrong, names the file your records are in, and points at
**Settings → Your data → Restore from a backup**. Nothing is deleted when a
start fails.

To see the state of the database without opening a window:

```powershell
.\PULSE.exe --check
```

It prints the schema version, the number of tables and records, and the
result of SQLite's own integrity check, then exits. From the source, the same
check is `python -m pulse --check`.
