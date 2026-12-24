# Running the PULSE account server

PULSE works with no server at all. Everything a student records lives in a
SQLite file on their own computer, and every feature works offline. This
server exists for one thing: so a student can sign in on a second computer and
find their work there, and so you find out when PULSE breaks.

Running it is a commitment, not a deployment step. Read "Before you start".

---

## Before you start

**You become responsible for other people's data, and most of them are
children.** That is not a disclaimer; it is the actual situation, and it has
consequences you cannot delegate to this software:

- **You need a lawful basis to hold it.** In the UK and EU that is UK/EU GDPR;
  in the United States, COPPA for under-13s and a patchwork of state
  student-privacy laws. The server refuses registrations under 13 and holds
  accounts for 13–15 year olds inactive until a guardian approves, which is
  the mechanism. The lawful basis is yours.
- **You need a privacy notice with your name on it.** `docs/privacy.md` is a
  factual description of what this software does, written so you can base one
  on it. It is not a privacy policy and it is not legal advice.
- **You need to be able to answer a parent.** "What do you hold about my
  child, and will you delete it?" has to have an answer. `--digest`,
  `/api/v1/auth/close` and `/api/v1/telemetry/forget` are the tools; being
  reachable is the part that is on you.
- **If you are under 18 yourself**, an adult has to take this on with you.
  Both app stores already require that for a developer account, and so does
  holding other children's records.

If that is more than you want, PULSE without a server is a complete
application and always will be. Nothing is disabled.

---

## What it holds

| Table | What is in it |
|---|---|
| `accounts` | Email, the name they chose, the **year** they were born, a guardian's email for under-16s, Argon2id password hash |
| `sessions` | One row per signed-in computer; refresh tokens stored as SHA-256 only |
| `sync_records` | A copy of the records a signed-in student chose to sync |
| `sync_conflicts` | The losing side of any conflict, kept rather than discarded |
| `telemetry_events` | Usage reports: counts, durations, error class names |
| `feedback_messages` | What students wrote and chose to send |

What it never holds: a full date of birth, a home address, a phone number, a
school name, or any record the desktop application cannot rebuild. **The
desktop database is the original; this is the copy.** If the server is lost,
students reconnect and push again.

---

## Running it on your own machine

```powershell
python -m pip install -r server/requirements.txt
```

```powershell
$env:PULSE_DEV_MODE = '1'; python -m pulse_server --port 8042
```

Development mode relaxes every safety check, so use it only on your own
machine: the signing key is a known constant, plain HTTP is allowed, and the
emails that would be sent are written to the log instead. Visit
`http://127.0.0.1:8042/docs` for the API, and `/dev/links` for the
confirmation and consent links that would have been emailed.

Point PULSE at it in **Settings → Your account → Create an account**, using
`http://127.0.0.1:8042` as the server address.

---

## Running it for real

For the practical side - which hosts actually keep a disk, the Dockerfile, the
Render and Compose configurations, and the checks to run before you tell
anybody the server exists - see **[docs/deploying.md](deploying.md)**. The
rest of this section is what those configurations are setting, and why.

### 1. A signing key

```powershell
python -m pulse_server --secret
```

Put it in `PULSE_SECRET_KEY`. Changing it later signs everybody out, which is
exactly what you want if it ever leaks. The server refuses to start without
one, with a short key, or with the development placeholder.

### 2. Email

The server refuses to start outside development without SMTP, and it should:
address confirmation and guardian consent both depend on an email arriving. A
server that silently drops the consent email leaves accounts nobody can
approve and nobody can diagnose. Any SMTP provider works; most have a free
tier larger than a school needs.

```
PULSE_SMTP_HOST=smtp.example.com
PULSE_SMTP_PORT=587
PULSE_SMTP_USER=...
PULSE_SMTP_PASSWORD=...
PULSE_SMTP_SENDER=pulse@yourdomain.example
```

### 3. HTTPS

`PULSE_BASE_URL` must be `https://` outside development, and the server
refuses to start if it is not. Passwords and reset links travel over it. Any
host that terminates TLS for you is fine; if you run your own proxy, pass
`--behind-proxy` so `X-Forwarded-For` is believed for rate limiting — and only
then, because anyone can send that header directly.

### 4. Somewhere the database survives a redeploy

```
PULSE_SERVER_DATA=/data
```

Point it at a mounted volume. A server whose database sits in the container
filesystem loses every account the next time it restarts, and students will
find out before you do.

### 5. Start it

```powershell
python -m pulse_server --check
```

```powershell
python -m pulse_server --host 0.0.0.0 --port 8000 --behind-proxy
```

`--check` validates the configuration and exits, which is what you want in a
deploy script before the container starts serving.

---

## Reading what comes in

Set `PULSE_ADMIN_TOKEN` to a long random string, then:

```powershell
python -m pulse_server --digest --days 7
```

That prints, as JSON: how many installs were seen, which versions they are on,
the errors grouped by type and screen, the slowest operations, and every
written message with its rating. The same thing is available over HTTP at
`GET /api/v1/admin/digest` with an `X-Admin-Token` header, if you would rather
read it from somewhere else.

This is the part that answers "so I get some feedback on how the app is
doing". Paste the digest into a conversation with whoever is working on PULSE
and it is immediately actionable: an error type plus the screen it happened on
is usually enough to find the bug.

---

## Honest limitations

- **Rate limiting is in-process.** It stops a script from one machine. Run more
  than one worker and each keeps its own counts; at that point the limit
  belongs in your reverse proxy.
- **SQLite, one process.** Fine for a school. If you need more than one worker,
  the storage layer needs replacing first — it is deliberately small and
  deliberately not hiding that behind an ORM.
- **No admin interface.** The digest is read-only JSON. Closing an account is
  the student's own button; there is no screen for you to do it on their
  behalf, by design.
- **No automated erasure schedule.** Nothing expires on its own. If you want a
  retention limit you have to delete rows yourself, and you should decide what
  that limit is before you launch rather than after somebody asks.
- **The desktop app trusts the address the student types.** It checks that the
  server answers like a PULSE server and refuses plain HTTP outside
  development, but a student who types the wrong address will get an error, not
  protection from a malicious one.
