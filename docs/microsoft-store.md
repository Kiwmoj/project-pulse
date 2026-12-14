# Putting PULSE on the Microsoft Store

Everything needed to submit the Windows build, including what it costs and
the one tool this repository cannot provide.

---

## What you need first

| | |
| --- | --- |
| **A Partner Center account** | A **one-off** registration fee - about **19 USD / £12** for an individual, with no yearly renewal. Register at <https://partner.microsoft.com/dashboard>. |
| **To be 18 or over, or an adult to register** | Microsoft will not register a minor. Someone over 18 registers, and the app is published under their name or their company's. |
| **The Windows SDK** | For `makeappx.exe`, which packs the package. `winget install Microsoft.WindowsSDK.10.0.26100`, about 1 GB. The free **MSIX Packaging Tool** from the Store can do the same job from the layout folder. |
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
python tools/build_msix.py --pack
```

That renders `AppxManifest.xml` from the identity above and the version in
`pulse/config/constants.py`, lays the application and the 41 tile images out
in `dist\msix`, and packs it into `dist\PULSE-1.0.0.msix` (about 170 MB).

Without `--pack` it stops at the layout folder, which the MSIX Packaging
Tool and Visual Studio both accept - and on any machine with the SDK, one
command finishes it:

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
| **Privacy policy URL** | Required for any app that handles personal information. Pulse keeps what the student types on their own machine and sends nothing anywhere - a one-page statement saying that satisfies it, and the Privacy section of the README can be published as one. |
| **Screenshots** | At least one, 1366×768 or larger. Take them with ⊞+Shift+S on the running application. |
| **Description, features, support contact** | Yours to write; the README is a fair source. |
| **Markets and price** | Free, all markets, unless you choose otherwise. |
| **Accessibility declaration** | Only claim it after testing with a screen reader - Pulse has not been tested with one. |

**Notes for certification**, because they answer what a tester will
otherwise query: *Pulse stores everything in one local SQLite database. It
has no accounts, makes no network connections and contains no advertising
or analytics. Backups and CSV exports are written only to a file the person
chooses in the save dialog.*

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

1. **Nothing has been packed or submitted.** The manifest, the tile images
   and the build script are written and tested as far as they can be without
   the SDK - the layout folder is built and verified, every image the
   manifest names is present, the executable is where it says it is - but
   `makeappx` has never run on it.
2. **The identity is a placeholder** until `store-identity.json` exists.
3. **x64 only.** No ARM64 build, so Pulse would be emulated on an ARM
   machine. Supporting it means building on or for ARM64 and submitting a
   bundle of both.
4. **170 MB**, most of it Qt. It is within the Store's limits and large for
   what it is.
5. **No accessibility claim**, because no screen-reader testing has been
   done.
6. **No licence file**, and Partner Center asks who holds the copyright.
