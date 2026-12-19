# Putting PULSE on the Mac App Store

This is the whole path, including the parts that cost money and the parts
that cannot be done from a Windows machine. Read the first section before
starting: two of the requirements are not about code at all.

---

## What you need before any of this is possible

| | |
| --- | --- |
| **A Mac** | A macOS application can only be built on macOS. `codesign`, `productbuild` and the macOS Qt libraries exist nowhere else, and there is no supported way to cross-build one from Windows. Any Mac from 2017 or later running macOS 12 or newer will do, and so will a rented cloud Mac. |
| **An Apple Developer Program membership** | **99 USD / £79 a year**, renewed annually. A free Apple ID is not enough: it cannot sign for the Store. |
| **To be 18 or over, or an adult to enrol** | Apple will not enrol a minor. Someone over 18 enrols - as an individual or an organisation - and the app is published under their name. |
| **Xcode** | Free from the Mac App Store, about 10 GB. It is what issues the certificates, even though Pulse is not an Xcode project. |
| **Python 3.11+ on that Mac** | `python3 -m pip install -r requirements.txt pyinstaller`. |

**iPhone and iPad are not possible with this code.** PySide6 (Qt for Python)
does not run on iOS, so PULSE cannot be submitted to the iOS App Store
without being rewritten in something that does - Swift, or a cross-platform
toolkit that targets iOS. This guide is the Mac App Store only.

---

## 1. Enrol and reserve the identity

1. Enrol at <https://developer.apple.com/programs/>. Allow a day or two:
   identity verification is not instant.
2. In **App Store Connect → Apps → +**, create a new macOS app. You choose:
   - **Name** - what appears on the Store. It must be unique across the
     whole Store, so "PULSE" alone is probably taken; "PULSE Training
     Journal" or similar is safer.
   - **Bundle ID** - registered under **Certificates, Identifiers & Profiles
     → Identifiers**, in the form `com.yourname.pulse`. It can never be
     changed afterwards.
   - **SKU** - any private string, e.g. `pulse-macos-1`.
3. Put that bundle ID into `pulse/config/constants.py`:

   ```python
   APP_BUNDLE_ID: Final[str] = "com.yourname.pulse"
   ```

   `pulse-macos.spec` reads it from there, so there is one place to change.

## 2. Create the two certificates

In **Xcode → Settings → Accounts → (your Apple ID) → Manage Certificates →
+**, create:

* **Mac App Distribution** - issues *3rd Party Mac Developer Application*,
  which signs the application;
* **Mac Installer Distribution** - issues *3rd Party Mac Developer
  Installer*, which signs the `.pkg` that gets uploaded.

`tools/build_macos.py --sign` looks for both by name and stops with a clear
message if either is missing.

## 3. Build it

```bash
git clone https://github.com/Kiwmoj/project-pulse.git
cd project-pulse
python3 -m venv .venv && source .venv/bin/activate
python3 -m pip install -r requirements.txt pyinstaller

python3 tools/build_macos.py          # dist/PULSE.app - run it, click around
python3 tools/build_macos.py --sign   # signs it and builds the .pkg to upload
```

The signing step walks the bundle from the inside out - every `.so`, `.dylib`
and framework first with the inherited sandbox, then the application itself
with `packaging/macos/Pulse.entitlements` - because macOS invalidates a
container's signature if anything inside it is signed afterwards.

## 4. Upload and submit

Upload `dist/PULSE-1.0.0.pkg` with **Transporter** (free, Mac App Store) or:

```bash
xcrun altool --upload-app -f dist/PULSE-1.0.0.pkg -t macos \
  -u your@appleid -p <app-specific-password>
```

Then complete the listing in App Store Connect:

| Field | What is true of Pulse |
| --- | --- |
| **Category** | Health & Fitness. |
| **Age rating** | 4+. No violence, no purchases, no user-generated content shared anywhere, no gambling. |
| **Privacy - data collection** | Not "Data Not Collected" any more, and answering it that way would be a false declaration. With no account and reporting off nothing leaves the Mac, but the app can do both, so declare what they send: **Contact Info -> Email Address** and **User Content** (the records themselves), used for *App Functionality* and linked to the account, for the optional account; **Diagnostics** and **Usage Data**, used for *Analytics*, not linked to identity, for the usage report. Declare nothing for tracking: there is none. |
| **Privacy policy URL** | Required. Publish `docs/privacy.md`, which covers the account and the usage report; the README's Privacy section alone is no longer the whole story. |
| **Screenshots** | 1280×800 or 1440×900, at least one. `docs/screenshots/` holds eight from the Windows build; Apple expects a Mac, so retake them there with ⇧⌘4 then Space once it runs. |
| **Description, keywords, support URL** | Yours to write. The repository's README is a reasonable source for the description; the support URL can be the GitHub issues page. |
| **Export compliance** | The build already declares `ITSAppUsesNonExemptEncryption = false`, so this is not asked at each upload. Pulse implements no encryption of its own: syncing uses HTTPS through the operating system's own stack, which is the standard exemption that declaration rests on. |
| **Sign-in information** | Pulse has an optional account, but nobody runs a PULSE server, so there is no demo account to hand over. Say exactly that in the review notes: every feature except syncing works signed out, and the reviewer should test it that way unless you have stood a server up from `docs/account-server.md`. |

**Review notes worth writing**, because they answer what a reviewer will
otherwise ask: *Pulse stores everything in a local SQLite database inside its
sandbox container and works fully without an account. It shows no
advertising. The `network.client` entitlement is for two optional things,
both off on a fresh install: an account, which copies records to a PULSE
server whose address the student types in - there is no default server - and
a usage report, offered in a dialog that lists what it sends. Outgoing only:
there is no `network.server` entitlement. Backups and CSV exports are written
only to a file the person chooses in the save panel, which is what the
user-selected-files entitlement is for.*

---

## What Apple is likely to ask about

* **The sandbox.** Everything Pulse writes goes to
  `~/Library/Application Support/Pulse`, which inside the sandbox is the
  app's own container (`~/Library/Containers/<bundle-id>/Data/Library/…`).
  No code change is needed; `pulse/config/paths.py` asks for the ordinary
  path and macOS redirects it. The data moves with the app and is removed
  when it is uninstalled.
* **Backups outside the container.** *Save a backup*, *Export as CSV* and
  *Restore from a backup* all go through a standard open or save panel, so
  the user-selected-files entitlement covers them. Nothing else touches a
  path the person did not pick.
* **The frameless window.** Pulse draws its own title bar and window
  buttons. This is allowed, but it means no native traffic lights: the
  close button is in the top right and ⌘Q quits. Mention it in the review
  notes if a reviewer queries the window chrome.
* **Nothing hidden.** No in-app purchase, no subscription, no advertising
  identifier, no third-party SDK: the dependencies are PySide6, Pydantic
  and PyQtGraph.

---

## Known gaps between this repository and a shippable Store build

Stated here rather than discovered during review:

1. **Nothing in this repository has been built or run on a Mac.** The macOS
   spec, the entitlements, the `.icns` icon and the build script were
   written on Windows and are correct by construction, not by having been
   executed. The first `python3 tools/build_macos.py` on a real Mac is where
   that gets proven.
2. **The bundle identifier is a placeholder** (`com.pulselabs.pulse`) and
   must be replaced with one registered to the account that submits.
3. **The build is for one architecture** - whichever Mac it is built on.
   A universal build needs universal Python and universal wheels; Apple
   Silicon-only is an acceptable submission, and Intel Macs are a shrinking
   share, but it is a choice to make deliberately.
4. **The copyright line** App Store Connect asks for is whoever enrols. The
   source is MIT-licensed (see `LICENSE`); that licenses the code and says
   nothing about who publishes the application.
5. **The weekly report PDF uses whatever fonts are installed.** On a Mac
   that means a different face from the Windows build. It is a cosmetic
   difference, not a failure.
6. **Pulse has never been tested on macOS**, full stop - not the frameless
   window's resize handles, not the PDF export, not the file panels. Budget
   time for a pass through every page on the Mac before uploading.

---

## If the Store is not the goal

The same unsigned bundle (`python3 tools/build_macos.py`) runs on any Mac
you control, and a Developer ID build - a different certificate, outside the
Store, notarised with `xcrun notarytool` - can be given to other people
without a yearly listing. That path is cheaper in effort and needs the same
99 USD membership.
