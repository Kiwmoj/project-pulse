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

## What it does not do

* **It stores nothing on the phone.** Everything it shows came from the server
  a moment ago, and everything you write goes straight there. Close the tab
  with no signal and you have lost what was on screen, not what you had saved.
* **It cannot create an account, and cannot reset a password.** Both need
  email, which the page cannot send on its own. Make the account in the
  desktop application.
* **It signs you out when you close the tab.** The session is deliberately not
  remembered: phones get handed around, and a student who signs in on a
  friend's should not still be signed in tomorrow. The cost is signing in
  again, which is the right way round.

## How a record gets from the phone to your computer

The same way a record gets from one computer to another. The page pushes it to
the server; your desktop picks it up on its next sync, which is the background
pass or **Settings → Your account → Sync now**. Nothing arrives on your
computer until that happens.

Records written on the phone are ordinary records. If you edit the same one on
two machines the later edit wins and the earlier is kept on the server, exactly
as described in [privacy.md](privacy.md).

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
