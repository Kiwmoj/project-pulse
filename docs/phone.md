# PULSE on a phone

There is no PULSE app for a phone and this is not one. It is a web page the
account server hands out at **`/app`**, so if your server is at
`https://pulse.example.com`, the phone goes to `https://pulse.example.com/app`.
Any phone browser will do, and there is nothing to install.

It is a **companion to the desktop application, not a replacement for it.** It
can do two things:

* look at what has been synced to your account, and
* add an activity or a journal entry.

That is the whole of it. Training plans, the exercise library, quests,
achievements, analytics, the study timer, recovery and settings are on the
desktop and are not here. The page says so rather than hiding it: when it is
showing you less than your account holds, it tells you how much less.

## Making an account on it

The sign-in screen offers **Create an account**, which asks for a name, an
email address, a password and the year you were born. The server's own rules
decide the rest, and the page reads them from `/api/v1/health` rather than
keeping a second copy: under the consent age it also asks for a parent or
guardian's address, and under the minimum age it refuses.

Registering signs you in straight away, but **nothing syncs until the address
is confirmed** - and, for a younger student, until a guardian has approved the
account. The page says so on a screen of its own, with a button to send the
email again and one to re-check once you have followed the link. Until then
the account exists and waits; nothing is lost.

That means a deployment with no working email cannot be signed up to. The
confirmation link is the gate, so `PULSE_SMTP_*` has to be real before this is
of use to anyone but you.

## What it does not do

* **It keeps no records on the phone.** Everything it shows came from the
  server a moment ago, and everything you write goes straight there. Close the
  tab with no signal and you have lost what was on screen, not what you had
  saved.
* **It cannot reset a password.** That one still needs the desktop
  application, which can send you a reset link.
* **It keeps the sign-in only if you ask it to.** "Keep me signed in" is
  ticked by default, so the phone remembers the sign-in across restarts until
  you press Sign out. Untick it on a phone other people use: then the sign-in
  lives only in that tab and is gone when the tab closes.
* **The sign-in is stored in the browser, and the accounts are stored on the
  server.** Each account, its sessions and its login attempts are rows in the
  server's database (`pulse-server.db`, next to `PULSE_SERVER_DATA`). Signing
  out ends the session on the server as well as on the phone.

## How a record gets from the phone to your computer

The same way a record gets from one computer to another. The page pushes it to
the server; your desktop picks it up on its next sync, which is the background
pass or **Settings → Your account → Sync now**. Nothing arrives on your
computer until that happens.

Records written on the phone are ordinary records. If you edit the same one on
two machines the later edit wins and the earlier is kept on the server, exactly
as described in [privacy.md](privacy.md). The desktop tells you when that has
happened - after a sync you asked for, in the status line under **Sync now**;
after one that ran on the timer, as a notice in the header that opens the
list - so an edit of yours that lost is not something you have to go looking
for.

## Turning it off

The page adds one sign-in form to whatever is on the open web. On a server that
only ever answers the desktop application, there is no reason to serve it:

```
PULSE_WEB_APP=off
```

The API is untouched either way - the page has no endpoints of its own. It
signs in and syncs through the same ones the desktop application uses, and is
refused in the same places.

## Trying it on your own machine

Start the local server as in [deploying.md](deploying.md), then open
`http://127.0.0.1:8000/app`. To reach it from a phone on the same network the
server has to listen on more than loopback, which means `PULSE_HOST=0.0.0.0`
and a `PULSE_BASE_URL` the phone can resolve - and at that point the traffic
is on a real network, so it wants HTTPS. Do that with a deployed server rather
than a laptop on the school wifi.

## What it is built from

Three files in `server/pulse_server/web/`: `index.html`, `app.css`, `app.js`.
No framework, no build step, no dependencies, nothing to compile. The page is
served under a content security policy that forbids inline script, which is
why the style and the script are their own files.

Two details in `app.js` are load-bearing and easy to break:

* **Timestamps** are written in SQLite's `strftime('%Y-%m-%d %H:%M:%f','now')`
  format, in UTC, because conflicts are decided by comparing those strings. An
  ISO timestamp with a `T` in it would beat every record the desktop ever
  wrote, since `T` sorts above a space.
* **Payloads** have to satisfy the same Pydantic model as a record written on
  the desktop, because arriving records are validated at the boundary. That is
  why the distance field appears only for the activity kinds that may carry
  one - PULSE refuses a distance on a strength session, so the page does not
  offer it.
