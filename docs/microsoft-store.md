# Putting PULSE on the Microsoft Store

Everything needed to submit the Windows build, including what it costs and
the one tool this repository cannot provide.

---

## What you need first

| | |
| --- | --- |
| **A Partner Center account** | A **one-off** registration fee - about **19 USD / £12** for an individual, with no yearly renewal. Register at <https://partner.microsoft.com/dashboard>. |
| **To be 18 or over, or an adult to register** | Microsoft will not register a minor. Someone over 18 registers, and the app is published under their name or their company's. |
| **`makeappx.exe`** | `python tools/fetch_sdk_tools.py` takes it from Microsoft's own build-tools package (21 MB, nothing installed, **no administrator rights**, signatures checked) and puts it in `.sdk`, where the build finds it. Installing the whole SDK with `winget install Microsoft.WindowsSDK.10.0.26100` also works and does need those rights. |
| **A built application** | `python tools/build_windows.py` - `tools/build_msix.py` runs it for you if `dist\PULSE` is not there yet. |

No code-signing certificate is needed. **Partner Center signs the package
itself during submission**, which is why `--sign` in the build script is
only for trying the package on your own machine.

---

## 1. Reserve the name and read off the identity

1. In Partner Center, **Apps and games → New product → MSIX or PWA app**.
2. Reserve a name. It must be unique across the whole Store, so plain
   "PULSE" is likely taken - "PULSE Training Journal", for instance.
3. Open **Product management → Product identity**. Three values are there:

   | Partner Center calls it | Goes into `store-identity.json` as |
   | --- | --- |
   | Package/Identity/Name | `identity_name` |
   | Package/Identity/Publisher | `publisher` |
   | Package/Properties/PublisherDisplayName | `publisher_display_name` |

4. Copy the template and fill it in:

   ```powershell
   Copy-Item packaging\store-identity.example.json packaging\store-identity.json
   notepad packaging\store-identity.json
   ```

   The build refuses to continue if any of them is malformed, which is
   cheaper than finding out after an upload.

## 2. Build the package

```powershell
python tools/fetch_sdk_tools.py     # once, if makeappx is not already here
python tools/build_msix.py --pack
```

That renders `AppxManifest.xml` from the identity above and the version in
`pulse/config/constants.py`, lays the application and the 41 tile images out
in `dist\msix`, and packs it into `dist\PULSE-1.0.0.msix` (about 170 MB).

This has been run: the package built from this repository is 72 MB, holds
428 files with a block map over all of them, and `makeappx` validated the
manifest while packing it. What has **not** happened is a submission - the
identity below is still a placeholder.

Without `--pack` it stops at the layout folder, which the MSIX Packaging
Tool and Visual Studio both accept, and one command finishes it anywhere
`makeappx` is present:

```powershell
makeappx pack /d dist\msix /p dist\PULSE-1.0.0.msix
```

### Trying it before submitting

A package has to be signed to install locally. Make a test certificate whose
subject is **exactly** the `publisher` value from the manifest, export it to
`packaging\pulse-local-test.pfx`, then:

```powershell
python tools/build_msix.py --pack --sign
Add-AppxPackage dist\PULSE-1.0.0.msix
```

The script prints the `New-SelfSignedCertificate` command if the file is
missing. This certificate has nothing to do with the Store.

## 3. Submit it

Upload the `.msix` in **Partner Center → your product → Submissions →
Packages**, then fill in the rest:

| Field | What is true of Pulse |
| --- | --- |
| **Category** | Health & fitness. |
| **Age rating** | Answer the IARC questionnaire honestly and it comes out at the lowest rating: no violence, no purchases, no chat, no gambling, no shared user content, no advertising. |
| **Privacy policy URL** | Required for any app that handles personal information, and Pulse now does: the optional account sends records to a PULSE server, and usage reports go to the same one. `docs/privacy.md` is written to be published as this page - do not publish a statement saying nothing leaves the machine, because with an account that is not true. |
| **Screenshots** | At least one, 1366×768 or larger. `docs/screenshots/` holds eight at 2160×1350, taken from the running application on demo records - usable as they are. |
| **Description, features, support contact** | Yours to write; the README is a fair source. |
| **Markets and price** | Free, all markets, unless you choose otherwise. |
| **Accessibility declaration** | Only claim it after testing with a screen reader - Pulse has not been tested with one. |

**Notes for certification**, because they answer what a tester will
otherwise query: *Pulse stores everything in one local SQLite database and
works fully without an account. It contains no advertising. The
`internetClient` capability is there for two optional things, both off on a
fresh install: an account, which copies records to a PULSE server whose
address the student types in - there is no default server, and no server is
run by us - and a usage report, which is offered in a dialog that says what
it sends before anything is sent. Signing out or switching reporting off
stops the connections. Backups and CSV exports are written only to a file the
person chooses in the save dialog.*

A tester who signs in will find no server to sign in to, because nobody is
running one. Say so in the notes and give them a build with the capability
removed, or stand one up from `docs/account-server.md` for the review.

---

## One thing to tell anyone who already uses Pulse

A packaged (MSIX) application's writes to `%LOCALAPPDATA%` are redirected by
Windows into the package's own storage:

```
%LOCALAPPDATA%\Packages\<package family name>\LocalCache\Local\Pulse\pulse.db
```

So someone moving from the plain `PULSE.exe` build to the Store build will
open an **empty** Pulse: their records are still in
`%LOCALAPPDATA%\Pulse\pulse.db`, untouched, but the packaged copy cannot see
them. The way across is the one Pulse already has - **Settings → Your data →
Save a backup** in the old build, then **Restore from a backup** in the new
one. It is worth saying in the Store description.

Uninstalling the Store version removes its storage with it, which is what
Microsoft requires of a packaged app. The plain build leaves the folder
behind.

---

## Known gaps between this repository and a submitted package

1. **The package builds, but nothing has been submitted.** `makeappx` has
   packed it and accepted the manifest; no upload has been attempted,
   because that needs an account and a reserved name.
2. **The identity is a placeholder** until `store-identity.json` exists, so
   the package that builds today would be refused by Partner Center. That
   is one file away.
3. **It has not been installed from the package.** Installing it locally
   means signing it with a test certificate (`--sign`), which needs a
   certificate whose subject matches the real publisher - so it is worth
   doing after step 1, not before.
4. **x64 only.** No ARM64 build, so Pulse would be emulated on an ARM
   machine. Supporting it means building on or for ARM64 and submitting a
   bundle of both.
5. **72 MB packed** (170 MB on disk), most of it Qt. Within the Store's
   limits, and large for what it is.
6. **No accessibility claim**, because no screen-reader testing has been
   done.
7. **The copyright holder** Partner Center asks for is whoever registers;
   the repository is MIT-licensed (see `LICENSE`), which licenses the source
   and says nothing about who publishes the application.
