# Putting the PULSE server somewhere

Read [docs/account-server.md](account-server.md) first. It covers what you
take on by running one, which matters more than any of this.

---

## The thing that decides everything: a disk that survives

PULSE stores accounts in a SQLite file. That file has to live somewhere that
is still there after a redeploy, a restart, or the host putting your service
to sleep and waking it again.

**Most free hosting tiers no longer give you one.** A free container's
filesystem is replaced on each of those events. A SQLite database written
there is not storage — it is a cache that happens to hold people's accounts,
and when it vanishes nothing announces it. You find out when a student cannot
sign in and their guardian's approval has to be done again.

The server refuses to start in production unless `PULSE_SERVER_DATA` points
somewhere, and refuses outright if it points inside a directory that container
hosts replace. That is not caution for its own sake; it is the only moment
where this failure is visible.

---

## Three ways, honestly compared

| | Costs | Disk survives | Reachable from | Good for |
|---|---|---|---|---|
| **This machine only** | Nothing at all | Yes — it's your disk | This computer | Trying it properly, one person |
| **A computer you own + a tunnel** | A domain, ~£10/year | Yes — it's your disk | Anywhere, over HTTPS | A school, a club, a family |
| **Fly.io** | Paid, roughly $5/mo | Yes — a real volume | Yes, built in | Proper hosting without running a machine |
| **Render / Railway free** | Free | **No** | Yes | Trying it out, nothing more |

### A. A computer you own (the free one)

Any machine that stays on. The database is on a disk you can see, back up and
carry away, which is also the best answer to "where is my child's data".

There are two versions of this, and the first needs nothing at all.

#### A1. Just you, on this machine

No account, no card, no domain, no Docker. The server is plain Python and runs
from this repository:

```powershell
.\deploy\run-local-server.ps1
```

That reads `%USERPROFILE%\PulseServer\.env`, which holds a real signing key
generated for this machine, and puts the database beside it. Then in PULSE:
**Settings → Your account → Create an account**, with `http://127.0.0.1:8000`
as the address.

Two things make this work without an email provider:

* **Plain HTTP is allowed, but only on loopback.** `http://127.0.0.1` never
  reaches a network, so there is nothing between the two ends to intercept and
  a certificate buys nothing. Point the same server at a LAN address or a
  public name and it refuses to start without `https://`, because *that*
  traffic crosses a wire somebody else may be on.
* **The emails are written to a folder** - `%USERPROFILE%\PulseServer\mail` -
  as plain text files. Open the newest one and click the link inside. The
  server refuses this arrangement the moment the address is one other people
  can reach, because then those emails would land on your disk and reach
  nobody.

This is **not** development mode. The signing key is real, the interactive API
browser is not served, and `/dev/links` - which would let anyone read the
confirmation tokens - is not there.

What it gives you: the whole account system, working, to try properly. What it
does not give you: a second computer, because nothing outside this machine can
reach `127.0.0.1`. For that, carry on.

#### A2. Other computers, over the internet

Same server, plus a public HTTPS address. The free way to get one without
opening a port on your router is a **Cloudflare Tunnel**. Your machine makes
an outbound connection to Cloudflare and traffic comes back down it, so your
router is untouched and your home address is never published.

1. **Get a domain and add it to Cloudflare.** The free Cloudflare plan is
   enough. The domain is the one real cost here - roughly £10 a year - and it
   is yours rather than rented from a host.
2. **Install cloudflared.** On Windows:

   ```powershell
   winget install --id Cloudflare.cloudflared
   ```

3. **Zero Trust → Networks → Tunnels → Create a tunnel**, pick *Cloudflared*,
   and run the install command it gives you. It registers the tunnel as a
   service, so it comes back after a reboot.
4. **Give it a public hostname** pointing at `http://localhost:8000` - say
   `pulse.yourdomain.example`.
5. **Edit `%USERPROFILE%\PulseServer\.env`:**

   ```
   PULSE_BASE_URL=https://pulse.yourdomain.example
   PULSE_BEHIND_PROXY=1
   ```

   and **remove `PULSE_MAIL_DIR`**, then configure SMTP - other people's
   confirmation emails have to actually reach them now, and the server
   refuses to start otherwise. On Gmail, `python -m pulse_server.mail_setup`
   will set `PULSE_BASE_URL`, remove `PULSE_MAIL_DIR` and fill in the SMTP
   settings for you: see [Email](#email). It does not touch
   `PULSE_BEHIND_PROXY` - that one is still yours to add, and the paragraph
   below is why.

   `PULSE_BEHIND_PROXY` is the one that is easy to miss and quietly awful to
   get wrong. Behind a tunnel every request arrives from the tunnel, so
   without it the rate limiter keys every caller to one address and the first
   student to mistype a password five times locks out the whole school. Do
   **not** set it on a server with nothing in front of it: then anybody can
   send an `X-Forwarded-For` header of their choosing and have a fresh
   allowance for every request, which is no rate limiting at all.
6. **Restart the server**, then check it from the outside:

   ```powershell
   python tools/check_deployment.py https://pulse.yourdomain.example
   ```

7. **On a phone**, open `https://pulse.yourdomain.example/app`. See
   [phone.md](phone.md).

`deploy/docker-compose.yml` runs both the server and the tunnel together if
you would rather use Docker. It already sets `PULSE_BEHIND_PROXY`.

The trade: your machine has to stay on and connected. If it is off, syncing
fails - which is survivable, because PULSE keeps working on every student's
own computer and sends what it has when the server comes back.

### B. Fly.io (the one that is not free but is proper hosting)

Volumes on Fly are real block storage attached to the machine, which is what
SQLite wants. Expect around $5/month for a small machine and a 1 GB volume.
**Check the current pricing page** - Fly's free allowance has changed more
than once and most articles about it are out of date.

`server/fly.toml` already mounts the volume at `/data`, forces HTTPS, sets the
health check, and keeps one machine running. It deliberately does **not**
scale to zero: a student syncing would wait for a cold start, and a machine
that stops holds the only copy of the write-ahead log.

It lives in `server/`, beside the Dockerfile, and has to. Fly builds with the
directory containing `fly.toml` as the Docker build context, and the
Dockerfile copies `requirements.txt` and `pulse_server/` from it. Put
`fly.toml` in a tidy `deploy/` folder instead and the build fails on the first
`COPY`, complaining about a file that is plainly right there.
`tests/test_fly_config.py` asserts the two stay together, along with the other
things that have to agree across three files: that the volume is mounted
exactly where `PULSE_SERVER_DATA` points, that Fly routes to the port the
server listens on, and that no secret is committed in `fly.toml`.

#### Deploying without flyctl on your machine

The normal route is `fly deploy` from your own computer. That is not always
possible, and on the machine PULSE was built on it is not: **Windows Smart App
Control blocks flyctl from running.** flyctl installs fine through winget and
then refuses to start, with "An Application Control policy has blocked this
file".

Smart App Control can be turned off - Windows Security → App & browser control
→ Smart App Control settings - but think before you do. **It cannot be turned
back on without reinstalling Windows.** Switching off a system-wide protection
permanently, to install one command-line tool, is a bad trade.

So deploy from GitHub Actions instead. flyctl runs on the Linux runner, which
needs nothing installed locally and touches no security setting on your
machine. Two workflows are in `.github/workflows/`:

| Workflow | When |
|---|---|
| `fly-setup.yml` | Once, by hand, from the Actions tab. Creates the app, creates the volume, sets the secrets. |
| `fly-deploy.yml` | On every push to `main` that touches `server/`, and on demand. Runs the tests first and refuses to deploy if any fail. |

Neither runs on `pull_request`. This repository is public, and a workflow with
the Fly token available to a fork's pull request hands that token to anybody
who opens one.

#### The order to do it in

1. **Make a Fly account** at fly.io and add a card. This part is yours: it is
   an account in your name with a payment method on it.

2. **Create an org-wide access token**, not an app-scoped deploy token.

   This catches people out, and the reason is worth saying: a *deploy* token
   is scoped to one app, and your app does not exist yet - the setup workflow
   is what creates it. A token scoped to nothing cannot create anything, and
   the error you get says "no access token available", which does not hint at
   that at all.

   On fly.io: your avatar, top right → **Account settings** → **Access
   tokens** → **Create token**. That page may call it a personal access token
   or an org token; either can create apps, which is what matters here. Copy
   it immediately - it is shown once.

   Once the app exists you can swap in a narrower app-scoped deploy token if
   you would rather, by replacing the `FLY_API_TOKEN` secret.

3. **Set up email.** Any SMTP provider. Do this before deploying: without it
   the server refuses to start, because every account would strand at the
   confirmation step.

4. **Add the repository secrets.** Settings → Secrets and variables → Actions:

   | Secret | Where it comes from |
   |---|---|
   | `FLY_API_TOKEN` | step 2 |
   | `PULSE_SECRET_KEY` | generated for you - see below |
   | `PULSE_ADMIN_TOKEN` | generated for you - see below |
   | `PULSE_SMTP_HOST` `PULSE_SMTP_USER` `PULSE_SMTP_PASSWORD` `PULSE_SMTP_SENDER` | step 3 |

   `PULSE_SECRET_KEY` and `PULSE_ADMIN_TOKEN` have already been generated into
   `deploy/fly-secrets.local.txt`, which is in `.gitignore` and must stay
   there. That file explains what each one can do if it leaks.

   You can paste them into the GitHub web interface, or set them from the
   command line, which avoids a mis-copy:

   ```powershell
   gh secret set PULSE_SECRET_KEY --repo Kiwmoj/project-pulse
   ```

   ```powershell
   gh secret set PULSE_ADMIN_TOKEN --repo Kiwmoj/project-pulse
   ```

   Each prompts for the value; paste it and press Enter. Nothing is echoed
   and nothing is written to your shell history.

5. **The name is already set**: `surya-the-goat`, in `server/fly.toml`, so
   the address will be `https://surya-the-goat.fly.dev`. Use exactly that name
   when you run the setup workflow, or the deploy looks for an app that is not
   there. To change it, edit `app = ` in that file and use the new name in
   both places.

6. **Run `Fly - first-time setup`** from the Actions tab, with that name and a
   region. Pick the one nearest the students who will use it - a server on the
   wrong continent adds more than a hundred milliseconds to every sync.
   `sjc` San Jose, `lax` Los Angeles, `iad` Virginia, `lhr` London, `fra`
   Frankfurt, `syd` Sydney. It creates the app and the volume and stages the
   secrets.

7. **Push, or run `Fly - deploy` by hand.** It runs the server's 340 tests,
   deploys, and then checks the live address from the outside - the same
   checks `tools/check_deployment.py` makes, as the last step of the job. If
   anything is wrong the deploy goes red rather than quietly succeeding.

#### If you would rather do it from a machine that can run flyctl

Another computer, a Mac, a Linux box, or Windows without Smart App Control:

```powershell
cd server
```

```powershell
fly launch --no-deploy --copy-config --name your-pulse-server
```

```powershell
fly volumes create pulse_data --size 1 --region sjc
```

```powershell
fly deploy --remote-only
```

`--remote-only` builds on Fly's builder, so you do not need Docker locally
either.

### C. Render or Railway

`deploy/render.yaml` is there and works, but it specifies a **paid** instance
with a disk, because the free tier has no persistent disk at all. If you
deploy this to Render's free tier it will refuse to start — which is the
server doing its job. If you genuinely want a throwaway demo, add
`PULSE_ALLOW_EPHEMERAL=1` and accept that everything in it goes away.

---

## Email

Without it, every account stops at the confirmation step and no guardian can
approve anything. The server refuses to start in production without it, for
that reason - and a server whose email is merely *broken* looks completely
healthy: it starts, it answers, it accepts a registration, and then nothing
arrives. So check it before anybody signs up:

```powershell
python -m pulse_server --test-email you@example.com
```

### Gmail

Works, and is the quickest thing to reach for if you already have an account.

```
PULSE_SMTP_HOST=smtp.gmail.com
PULSE_SMTP_PORT=587
PULSE_SMTP_TLS=1
PULSE_SMTP_USER=you@gmail.com
PULSE_SMTP_PASSWORD=<an app password>
PULSE_SMTP_SENDER=you@gmail.com
```

**It has to be an App Password.** Your normal Google password will not work -
Google finished removing plain-password SMTP in May 2025, and you will get a
`535` authentication failure. An App Password needs 2-Step Verification turned
on first:

> myaccount.google.com → **Security** → turn on **2-Step Verification** →
> then **App passwords** → create one, name it `PULSE`

It is sixteen characters. Copy it straight into `PULSE_SMTP_PASSWORD`. Note
that changing your Google password revokes every app password you have made,
so if email stops working months from now, that is the first thing to check.

**A window will fill these in for you**, if you would rather not edit the file
by hand:

```powershell
python -m pulse_server.mail_setup
```

It writes the Gmail settings above and the public address, takes the spaces out
of the App Password, removes `PULSE_MAIL_DIR`, and sends a test message from
the same box. The password is typed into a field rather than left sitting in a
text file, and it never goes on a command line, where a process listing would
show it. The old settings file is copied to a timestamped `.bak-` beside it
first, because that file also holds the signing key.

It checks two things before saving, both of which otherwise fail quietly: that
the password really is an App Password - sixteen letters, no digits, since
Gmail answers a normal password by hanging up rather than explaining - and that
the public address is `https://`, not the `127.0.0.1` the file starts with.

Two things worth knowing before you use your own address:

* **It is the "from" on every email a student or a parent receives.** A
  guardian deciding whether to approve their child's account will see it. That
  is fine for yourself or a handful of friends; for a class, a separate
  address reads better and keeps your personal inbox out of it.
* **Free Gmail sends about 500 a day.** Ample for a school, and worth knowing
  it is not unlimited.

### Anything else

Resend, Brevo, Mailgun and the rest all work the same way and have free tiers;
fill in the same five values. Most want the sending domain verified before
they will deliver anything, which is the step that takes a day when DNS is
slow - start it early.

### Or no provider at all

For a server on `127.0.0.1` that only you use, set `PULSE_MAIL_DIR` instead
and the emails are written there as text files you open and click. The server
refuses that arrangement on any address other people can reach, because then
those emails would land on your disk and reach nobody.

## Before you tell anybody it exists

```powershell
python -m pulse_server --check
```

Validates the configuration and that the database directory is writable,
without creating anything or starting the server. Run it in your deploy script.

Then, against the deployed address:

```powershell
python tools/check_deployment.py https://pulse.yourdomain.example --admin-token YOUR_TOKEN
```

That asks the questions a student's computer will ask, plus the ones that are
quiet when you get them wrong:

- Is it actually HTTPS?
- Is it still in development mode, with `/docs` and — much worse —
  `/dev/links` open? That second one lists the confirmation and consent links
  the server issues, so anybody who finds it can take over any account.
- Is email configured, or will every account strand?
- Does the guardian-consent link open a page rather than acting on a `GET`?
- Is the digest readable without a token?

It exits non-zero if anything is wrong, so it can gate a deploy. The deploy
workflow runs it as its last step, so a deployment that builds but is
misconfigured goes red rather than quietly succeeding.

### Then, in the application

1. **Settings → Your account → Create an account**, with your server's
   address. A student under 16 is asked for a guardian's email here.
2. Confirm the address from the email. Nothing syncs until you do, and the
   Settings page says so in words: *"Not syncing yet: waiting for your email
   address to be confirmed."*
3. Record something, wait a minute, and check the server has it:

   ```powershell
   python -m pulse_server --digest --days 1
   ```

   Syncing runs about eight seconds after PULSE starts and then roughly every
   fifteen minutes, so you do not have to press anything - but **Sync now** is
   there if you are impatient.

### And on a phone

Once the server is up, open **`https://your-address/app`** on a phone and sign
in with the account you just made. That is the whole of the phone version: a
page the server hands out, described in [phone.md](phone.md). It reads what
has been synced and adds an activity or a journal entry; everything else is on
the desktop.

Two things to know before you hand the address to anybody:

* **Accounts cannot be made from the phone.** The page has no sign-up and no
  password reset, because both need email it cannot send on its own. Students
  make the account in the desktop application first.
* **It is one more sign-in form on the open web.** Set `PULSE_WEB_APP=0` on a
  server that only ever answers the desktop application.

---

## Backing it up

Nothing does this for you. The database is one file:

```powershell
docker compose exec pulse sqlite3 /data/pulse-server.db ".backup '/data/backup.db'"
```

Copy it somewhere else, on a schedule you actually keep. The desktop
application is the original and students can push again, so losing the server
is survivable — but a guardian's consent is not something you want to ask for
twice.

---

## What is not done

- **None of this has been deployed.** The Dockerfile, `fly.toml`,
  `render.yaml`, the compose file and both GitHub workflows are written and
  they parse; the server runs correctly with container-style environment
  variables; the server's 340 tests pass under exactly the command the deploy
  workflow runs; and `tools/check_deployment.py` has been run against both a
  development and a production-mode server, failing the first and passing the
  second. But **no image has ever been built** - there is no Docker on the
  machine this was written on, and flyctl will not run there either - and
  nothing has touched a real host. Expect to fix something on the first try.
  The likeliest candidates are a flyctl flag that has changed and the exact
  shape of `flyctl volumes list` output.
- **The deploy workflow has never run.** It is correct as far as it can be
  checked without a Fly account, which is not the same as working.
- **The server's tests run in CI; the desktop application's do not.** The
  deploy workflow installs only `server/requirements.txt`, because PySide6 on
  a runner is a slow install for a workflow whose job is to ship the server.
  The 1,077 desktop tests still have to be run locally before pushing.
- **One machine only.** The rate limiter keeps its counts in memory and the
  database is a single SQLite file. A second instance would have its own of
  both. Scaling means replacing the storage layer first, and the storage layer
  is deliberately small and honest about being SQLite rather than hiding it
  behind an ORM.
- **No backup runs by itself.** See *Backing it up* above, and decide on a
  schedule before launch rather than after somebody asks.
