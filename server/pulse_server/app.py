"""The HTTP layer.

One decision here is worth more than the rest: **the links in emails do not
act on GET.** Mail providers follow links in messages to scan them, so a
consent link that approved an account when fetched would have Outlook
approving children's accounts the moment the email arrived. Every link opens a
page with a button, and the page's form posts. The same goes for address
confirmation and password resets.
"""

from __future__ import annotations

import hmac
import logging
import os
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

import urllib.parse

from pulse_server import __version__, google_auth, security, webapp
from pulse_server.accounts import Accounts, LinkRequest
from pulse_server.config import Settings, load_settings
from pulse_server.errors import (
    ApiError,
    Forbidden,
    NotAuthenticated,
    ServiceUnavailable,
    TooManyAttempts,
    ValidationFailed,
)
from pulse_server.mail import build_mailer, compose
from pulse_server.ratelimit import Limit, RateLimiter
from pulse_server.schemas import (
    AccountResponse,
    ChangePasswordRequest,
    CloseAccountRequest,
    EmailRequest,
    EventsRequest,
    FeedbackRequest,
    ForgetRequest,
    GoogleExchangeRequest,
    LoginRequest,
    PushRequest,
    RefreshRequest,
    RegisterRequest,
    ResetConfirmRequest,
    TokenResponse,
)
from pulse_server.storage import Account, Store
from pulse_server.sync import IncomingRecord, SyncStore
from pulse_server.telemetry import ClientInfo, IncomingEvent, Telemetry

logger = logging.getLogger("pulse_server")

API = "/api/v1"

REGISTER_LIMIT = Limit(5, 3600)
LOGIN_LIMIT = Limit(20, 900)
RESET_LIMIT = Limit(5, 3600)
FEEDBACK_LIMIT = Limit(20, 3600)
EVENTS_LIMIT = Limit(120, 3600)


def _client_address(request: Request) -> str:
    """Caller address, trusting a proxy header only when told to.

    ``X-Forwarded-For`` is set by whoever is in front of the server, and
    anybody can send it directly, so it is only believed when the deployment
    says a proxy is there.
    """
    if getattr(request.app.state, "behind_proxy", False):
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()[:64]
    return (request.client.host if request.client else "unknown")[:64]


#: Only a listener on the machine running PULSE is a legitimate destination
#: for a sign-in code. Anything else makes this server an open redirect that
#: hands somebody's sign-in to whoever wrote the link.
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _is_loopback_redirect(target: str) -> bool:
    """Whether a sign-in may be handed back to this address."""
    if not target:
        return False
    try:
        parsed = urllib.parse.urlparse(target)
    except ValueError:
        return False
    host = (parsed.hostname or "").strip("[]").lower()
    return parsed.scheme == "http" and host in _LOOPBACK_HOSTS


def account_payload(accounts: Accounts, account: Account) -> dict[str, Any]:
    needs = bool(account.guardian_email)
    given = account.guardian_consent_at is not None
    return AccountResponse(
        id=account.id,
        email=account.email,
        display_name=account.display_name,
        birth_year=account.birth_year,
        email_verified=account.email_verified,
        guardian_consent_required=needs,
        guardian_consent_given=given,
        can_sync=account.email_verified and (given or not needs) and account.is_active,
        created_at=account.created_at,
    ).model_dump()


# --------------------------------------------------------------- dependencies
#
# These live at module level on purpose. This module uses postponed annotation
# evaluation, so every annotation is a string that FastAPI resolves against
# module globals. A dependency alias defined inside create_app() is not in
# those globals: FastAPI cannot resolve it, silently decides the parameter must
# be a query parameter, and every signed-in route starts answering 422 asking
# for `?account=`. Keeping them here is what makes the annotations resolvable.


def signed_in(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
) -> Account:
    """The account behind a bearer token, or refuse."""
    settings: Settings = request.app.state.settings
    accounts: Accounts = request.app.state.accounts

    if not authorization or not authorization.lower().startswith("bearer "):
        raise NotAuthenticated("Sign in to do that.")
    token = authorization.split(" ", 1)[1].strip()
    try:
        claims = security.read_access_token(token, secret=settings.secret_key)
    except security.TokenInvalid as exc:
        raise NotAuthenticated(str(exc), code="token_invalid") from exc

    account = accounts.by_id(int(claims["sub"]))
    if account is None or not account.is_active:
        raise NotAuthenticated("Sign in again.", code="account_gone")
    # An access token would otherwise outlive a sign-out by up to its lifetime,
    # so the session behind it is checked too.
    if not accounts.session_live(str(claims.get("sid", ""))):
        raise NotAuthenticated(
            "This computer was signed out. Sign in again.", code="session_revoked"
        )
    return account


SignedIn = Annotated[Account, Depends(signed_in)]


def ready(request: Request, account: SignedIn) -> Account:
    """Signed in, address confirmed, and a guardian has approved if needed."""
    request.app.state.accounts.require_ready(account)
    return account


Ready = Annotated[Account, Depends(ready)]


def admin(
    request: Request,
    x_admin_token: Annotated[str | None, Header()] = None,
) -> bool:
    """Guard the digest endpoints with a shared token from the environment."""
    expected = os.environ.get("PULSE_ADMIN_TOKEN", "").strip()
    if not expected:
        raise ServiceUnavailable(
            "No admin token is configured on this server, so the digest is "
            "unavailable. Set PULSE_ADMIN_TOKEN.",
            code="admin_disabled",
        )
    if not x_admin_token or not hmac.compare_digest(x_admin_token, expected):
        raise Forbidden("That admin token is not right.", code="bad_admin_token")
    return True


AdminOnly = Annotated[bool, Depends(admin)]


def create_app(settings: Settings | None = None, *, store: Store | None = None) -> FastAPI:
    config = settings or load_settings()
    app = FastAPI(
        title="PULSE account server",
        version=__version__,
        description=(
            "Accounts and record syncing for the PULSE desktop application. "
            "The desktop application is the original; this server holds a copy."
        ),
        docs_url="/docs" if config.dev_mode else None,
        redoc_url=None,
    )

    db = store or Store(config.database_path)
    db.create_schema()

    app.state.settings = config
    app.state.store = db
    app.state.accounts = Accounts(db, config)
    app.state.sync = SyncStore(db)
    app.state.telemetry = Telemetry(db)
    app.state.limiter = RateLimiter()
    app.state.mailer = build_mailer(config, logger)
    app.state.behind_proxy = False
    app.state.sent_links = []  # dev only; see /dev/links

    # ------------------------------------------------------------ plumbing

    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content=exc.as_payload())

    @app.middleware("http")
    async def _headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Cache-Control"] = "no-store"
        if not config.dev_mode:
            response.headers["Strict-Transport-Security"] = (
                "max-age=31536000; includeSubDomains"
            )
        return response

    def limit(request: Request, bucket: str, rule: Limit) -> None:
        key = f"{bucket}:{_client_address(request)}"
        if not app.state.limiter.check(key, rule):
            raise TooManyAttempts(
                f"Too many requests. This endpoint allows {rule.describe()}."
            )

    def deliver(link: LinkRequest) -> None:
        message = compose(link, config)
        try:
            app.state.mailer.send(message)
        except Exception:
            logger.exception("Could not send the %r email", link.purpose)
            raise ServiceUnavailable(
                "The confirmation email could not be sent. Try again shortly.",
                code="email_failed",
            ) from None
        if config.dev_mode:
            app.state.sent_links.append(
                {"purpose": link.purpose, "to": link.address, "token": link.token}
            )

    # ------------------------------------------------------------------ meta

    @app.get(f"{API}/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "version": __version__,
            "google_sign_in": config.google_sign_in_ready,
            "registration_open": config.registration_open,
            "accepts_telemetry": config.accept_telemetry,
            "min_age": config.min_age,
            "consent_age": config.consent_age,
            "can_send_email": config.can_send_email,
        }

    # ------------------------------------------------------------- accounts

    @app.post(f"{API}/auth/register", status_code=201)
    def register(body: RegisterRequest, request: Request) -> dict[str, Any]:
        limit(request, "register", REGISTER_LIMIT)
        accounts: Accounts = app.state.accounts
        result = accounts.register(
            email=body.email,
            password=body.password,
            display_name=body.display_name,
            birth_year=body.birth_year,
            guardian_email=body.guardian_email,
        )
        deliver(result.verification)
        if result.consent:
            deliver(result.consent)
        tokens = accounts.start_session(result.account, device_label=body.device_label)
        return {
            "account": account_payload(accounts, result.account),
            "tokens": TokenResponse(
                access_token=tokens.access_token,
                refresh_token=tokens.refresh_token,
                expires_in=tokens.expires_in,
            ).model_dump(),
            "next_step": (
                "guardian_consent" if result.consent else "verify_email"
            ),
        }

    @app.post(f"{API}/auth/login")
    def login(body: LoginRequest, request: Request) -> dict[str, Any]:
        limit(request, "login", LOGIN_LIMIT)
        accounts: Accounts = app.state.accounts
        account = accounts.authenticate(
            email=body.email, password=body.password, source=_client_address(request)
        )
        tokens = accounts.start_session(account, device_label=body.device_label)
        return {
            "account": account_payload(accounts, account),
            "tokens": TokenResponse(
                access_token=tokens.access_token,
                refresh_token=tokens.refresh_token,
                expires_in=tokens.expires_in,
            ).model_dump(),
        }

    @app.post(f"{API}/auth/refresh")
    def refresh(body: RefreshRequest) -> dict[str, Any]:
        accounts: Accounts = app.state.accounts
        account, tokens = accounts.refresh_session(body.refresh_token)
        return {
            "account": account_payload(accounts, account),
            "tokens": TokenResponse(
                access_token=tokens.access_token,
                refresh_token=tokens.refresh_token,
                expires_in=tokens.expires_in,
            ).model_dump(),
        }

    @app.post(f"{API}/auth/logout")
    def logout(body: RefreshRequest) -> dict[str, Any]:
        ended = app.state.accounts.end_session(body.refresh_token)
        return {"signed_out": ended}

    @app.post(f"{API}/auth/logout-everywhere")
    def logout_everywhere(account: SignedIn) -> dict[str, Any]:
        return {"sessions_ended": app.state.accounts.end_all_sessions(account)}

    @app.get(f"{API}/auth/me")
    def me(account: SignedIn) -> dict[str, Any]:
        return account_payload(app.state.accounts, account)

    @app.post(f"{API}/auth/resend-verification")
    def resend(account: SignedIn, request: Request) -> dict[str, Any]:
        limit(request, "resend", RESET_LIMIT)
        link = app.state.accounts.resend_verification(account)
        if link is None:
            return {"sent": False, "detail": "That address is already confirmed."}
        deliver(link)
        return {"sent": True}

    @app.post(f"{API}/auth/password-reset")
    def password_reset(body: EmailRequest, request: Request) -> dict[str, Any]:
        limit(request, "reset", RESET_LIMIT)
        link = app.state.accounts.begin_password_reset(body.email)
        if link is not None:
            deliver(link)
        # The same answer either way: whether an address has an account is not
        # something an unauthenticated caller gets to learn.
        return {
            "detail": (
                "If there is an account with that address, a reset link is on "
                "its way. Check the inbox, and the spam folder."
            )
        }

    @app.post(f"{API}/auth/password-reset/confirm")
    def password_reset_confirm(body: ResetConfirmRequest) -> dict[str, Any]:
        account = app.state.accounts.complete_password_reset(body.token, body.password)
        return {
            "detail": "Password changed. Every computer was signed out.",
            "email": account.email,
        }

    @app.post(f"{API}/auth/password")
    def change_password(body: ChangePasswordRequest, account: SignedIn) -> dict[str, Any]:
        app.state.accounts.change_password(
            account, body.current_password, body.new_password
        )
        return {"detail": "Password changed."}

    @app.post(f"{API}/auth/close")
    def close_account(body: CloseAccountRequest, account: SignedIn) -> dict[str, Any]:
        accounts: Accounts = app.state.accounts
        ok, _ = security.verify_password(account.password_hash, body.password)
        if not ok:
            raise ValidationFailed(
                "That is not your password.", code="wrong_password", status=401
            )
        accounts.close_account(account, erase=body.erase_synced_records)
        return {
            "detail": (
                "The account is closed and its copy on the server erased. "
                "Your records on this computer are untouched."
            )
        }

    # ----------------------------------------------------------------- sync

    @app.post(f"{API}/sync/push")
    def sync_push(body: PushRequest, account: Ready) -> dict[str, Any]:
        result: SyncStore = app.state.sync
        pushed = result.push(
            account.id,
            [
                IncomingRecord(
                    kind=r.kind,
                    uuid=r.uuid,
                    payload=r.payload,
                    updated_at=r.updated_at,
                    deleted=r.deleted,
                )
                for r in body.records
            ],
            device_label=body.device_label,
        )
        return {
            "revision": pushed.revision,
            "stored": pushed.stored,
            "rejected_older": pushed.rejected,
            "replaced": pushed.replaced,
            "outcomes": [
                {
                    "uuid": o.uuid,
                    "kind": o.kind,
                    "status": o.status,
                    "revision": o.revision,
                    "replaced": o.replaced,
                }
                for o in pushed.outcomes
            ],
        }

    @app.get(f"{API}/sync/pull")
    def sync_pull(
        account: Ready,
        since: Annotated[int, Query(ge=0)] = 0,
        limit_: Annotated[int, Query(ge=1, le=500, alias="limit")] = 500,
    ) -> dict[str, Any]:
        result = app.state.sync.pull(account.id, since=since, limit=limit_)
        return {
            "revision": result.revision,
            "records": result.records,
            "more": result.more,
        }

    @app.get(f"{API}/sync/summary")
    def sync_summary(account: Ready) -> dict[str, Any]:
        return app.state.sync.summary(account.id)

    @app.get(f"{API}/sync/conflicts")
    def sync_conflicts(
        account: Ready, limit_: Annotated[int, Query(ge=1, le=500, alias="limit")] = 100
    ) -> dict[str, Any]:
        return {"conflicts": app.state.sync.conflicts(account.id, limit=limit_)}

    # ------------------------------------------------------------ telemetry

    def _client(info) -> ClientInfo:
        return ClientInfo(
            install_id=info.install_id,
            app_version=info.app_version,
            platform=info.platform,
            schema_version=info.schema_version,
        )

    @app.post(f"{API}/telemetry/events", status_code=202)
    def telemetry_events(
        body: EventsRequest,
        request: Request,
        authorization: Annotated[str | None, Header()] = None,
    ) -> dict[str, Any]:
        if not config.accept_telemetry:
            raise ServiceUnavailable(
                "This server does not accept usage reports.", code="telemetry_off"
            )
        limit(request, "events", EVENTS_LIMIT)
        account_id = None
        if authorization:
            try:
                account = signed_in(request, authorization)
                app.state.accounts.require_ready(account)
                account_id = account.id
            except ApiError:
                # A report is not worth refusing over a stale token; it is
                # simply recorded without an account against it.
                account_id = None
        written = app.state.telemetry.record_events(
            [IncomingEvent(kind=e.kind, payload=e.payload, occurred_at=e.occurred_at)
             for e in body.events],
            client=_client(body.client),
            account_id=account_id,
        )
        return {"recorded": written}

    @app.post(f"{API}/telemetry/feedback", status_code=201)
    def telemetry_feedback(
        body: FeedbackRequest,
        request: Request,
        authorization: Annotated[str | None, Header()] = None,
    ) -> dict[str, Any]:
        limit(request, "feedback", FEEDBACK_LIMIT)
        account_id = None
        if authorization:
            try:
                account_id = signed_in(request, authorization).id
            except ApiError:
                account_id = None
        new_id = app.state.telemetry.record_feedback(
            message=body.message,
            client=_client(body.client),
            rating=body.rating,
            category=body.category,
            contact=body.contact,
            account_id=account_id,
        )
        return {"id": new_id, "detail": "Thank you - this reaches whoever builds PULSE."}

    @app.post(f"{API}/telemetry/forget")
    def telemetry_forget(body: ForgetRequest) -> dict[str, Any]:
        removed = app.state.telemetry.forget_install(body.install_id)
        return {
            "removed": removed,
            "detail": "Everything this install ever reported has been erased.",
        }

    # ---------------------------------------------------------------- admin

    @app.get(f"{API}/admin/digest")
    def admin_digest(
        _: AdminOnly,
        days: Annotated[int, Query(ge=1, le=90)] = 7,
        limit_: Annotated[int, Query(ge=1, le=200, alias="limit")] = 25,
    ) -> dict[str, Any]:
        return app.state.telemetry.digest(days=days, limit=limit_)

    @app.post(f"{API}/admin/feedback/{{feedback_id}}/handled")
    def admin_handled(
        feedback_id: int, _: AdminOnly
    ) -> dict[str, Any]:
        return {"updated": app.state.telemetry.mark_handled(feedback_id)}

    # ----------------------------------------------------- google sign-in

    @app.get("/auth/google/start")
    def google_start(request: Request, redirect: str = "", state: str = "") -> Any:
        """Send the browser to Google, remembering where to come back to."""
        if not config.google_sign_in_ready:
            raise ServiceUnavailable(
                "This server has not been set up for Google sign-in.",
                code="google_not_configured",
            )
        if not _is_loopback_redirect(redirect):
            # Without this the server is an open redirect that hands a
            # sign-in code to whatever address somebody puts in the link. The
            # only legitimate destination is a listener on the machine running
            # PULSE, which is always loopback.
            raise ValidationFailed(
                "That is not a address this server will send a sign-in back to.",
                code="bad_redirect",
            )
        limit(request, "google", LOGIN_LIMIT)
        handle = google_auth.new_state()
        app.state.store.execute(
            "INSERT INTO google_sign_ins (state, redirect_uri) VALUES (?, ?)",
            (handle, redirect),
        )
        return RedirectResponse(
            google_auth.authorisation_url(
                client_id=config.google_client_id or "",
                redirect_uri=config.google_redirect_uri,
                state=handle,
            ),
            status_code=302,
        )

    @app.get("/auth/google/callback", response_class=HTMLResponse)
    def google_callback(
        code: str = "", state: str = "", error: str = ""
    ) -> Any:
        """Where Google sends the browser back."""
        if error:
            return page(
                "Sign-in cancelled",
                f"<h1>Google sign-in did not finish</h1><p>{error}</p>"
                "<p class='quiet'>Nothing has changed. You can close this "
                "and try again in PULSE.</p>",
            )
        row = app.state.store.one(
            "SELECT * FROM google_sign_ins WHERE state = ?", (state,)
        )
        if row is None or row["used_at"] is not None:
            return page(
                "Sign-in not recognised",
                "<h1>That sign-in has expired</h1><p>Start again from PULSE.</p>",
                status=400,
            )

        accounts: Accounts = app.state.accounts
        try:
            id_token = google_auth.exchange_code(
                code=code,
                client_id=config.google_client_id or "",
                client_secret=config.google_client_secret or "",
                redirect_uri=config.google_redirect_uri,
            )
            identity = google_auth.read_identity(
                id_token, client_id=config.google_client_id or ""
            )
        except ApiError as problem:
            return page(
                "Sign-in failed",
                f"<h1>Google sign-in failed</h1><p>{problem.message}</p>",
                status=problem.status,
            )

        existing = accounts.account_for_google(identity.email)
        one_time = security.new_refresh_token()
        app.state.store.execute(
            """
            UPDATE google_sign_ins
            SET code = ?, email = ?, display_name = ?, subject = ?,
                account_id = ?, needs_profile = ?
            WHERE state = ?
            """,
            (
                one_time,
                identity.email,
                identity.display_name,
                identity.subject,
                existing.id if existing else None,
                0 if existing else 1,
                state,
            ),
        )
        target = (
            f"{row['redirect_uri']}?code={urllib.parse.quote(one_time)}"
            f"&needs={'profile' if existing is None else 'nothing'}"
        )
        return RedirectResponse(target, status_code=302)

    @app.post(f"{API}/auth/google/exchange")
    def google_exchange(body: GoogleExchangeRequest) -> dict[str, Any]:
        """Swap the one-time code for ordinary PULSE tokens."""
        accounts: Accounts = app.state.accounts
        row = app.state.store.one(
            "SELECT * FROM google_sign_ins WHERE code = ?", (body.code,)
        )
        if row is None or row["used_at"] is not None:
            raise NotAuthenticated(
                "That sign-in has already been used. Start again.",
                code="google_code_spent",
            )
        age_seconds = int(
            app.state.store.scalar(
                "SELECT CAST((julianday('now') - julianday(created_at)) * 86400 AS INTEGER) "
                "FROM google_sign_ins WHERE code = ?",
                (body.code,),
            )
            or 0
        )
        if age_seconds > google_auth.CODE_TTL_SECONDS:
            raise NotAuthenticated(
                "That sign-in took too long. Start again.", code="google_code_expired"
            )

        if row["account_id"] is not None:
            account = accounts.by_id(int(row["account_id"]))
            if account is None or not account.is_active:
                raise NotAuthenticated("Sign in again.", code="account_gone")
            account = accounts.adopt_google_account(account)
            created = None
        else:
            if body.birth_year is None:
                # Google does not know anybody's age and never will. A new
                # account cannot be made without it.
                raise ValidationFailed(
                    "PULSE needs the year you were born before it can make the "
                    "account.",
                    code="needs_profile",
                )
            created = accounts.create_from_google(
                email=str(row["email"]),
                display_name=str(row["display_name"] or ""),
                birth_year=body.birth_year,
                guardian_email=body.guardian_email,
            )
            account = created.account
            if created.consent:
                deliver(created.consent)

        app.state.store.execute(
            "UPDATE google_sign_ins SET used_at = datetime('now') WHERE code = ?",
            (body.code,),
        )
        tokens = accounts.start_session(account, device_label=body.device_label)
        return {
            "account": account_payload(accounts, account),
            "tokens": TokenResponse(
                access_token=tokens.access_token,
                refresh_token=tokens.refresh_token,
                expires_in=tokens.expires_in,
            ).model_dump(),
            "next_step": (
                "guardian_consent"
                if created and created.consent
                else "nothing"
            ),
        }

    # ------------------------------------------------------- browser pages

    def page(title: str, body: str, *, status: int = 200) -> HTMLResponse:
        return HTMLResponse(
            status_code=status,
            content=f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<title>{title} - PULSE</title>
<style>
 :root {{ color-scheme: light }}
 body {{ font: 16px/1.6 system-ui, -apple-system, "Segoe UI", sans-serif;
        background: #F1F3EC; color: #13170F; margin: 0;
        display: grid; place-items: center; min-height: 100vh; padding: 24px }}
 main {{ background: #fff; border-radius: 18px; padding: 32px; max-width: 34rem;
         box-shadow: 0 1px 3px rgba(0,0,0,.08) }}
 h1 {{ margin: 0 0 .5rem; font-size: 1.5rem }}
 .mark {{ width: 44px; height: 44px; border-radius: 12px; background: #13170F;
          display: grid; place-items: center; margin-bottom: 18px }}
 .mark span {{ width: 20px; height: 3px; background: #C8F24B; border-radius: 2px }}
 button {{ font: inherit; font-weight: 600; background: #C8F24B; color: #141A08;
           border: 0; border-radius: 12px; padding: .7rem 1.4rem; cursor: pointer }}
 button:hover {{ filter: brightness(.96) }}
 ul {{ padding-left: 1.2rem }} li {{ margin: .3rem 0 }}
 .quiet {{ color: #5A6150; font-size: .92rem }}
</style></head>
<body><main><div class="mark"><span></span></div>{body}</main></body></html>""",
        )

    @app.get("/verify-email", response_class=HTMLResponse)
    def verify_page(token: str = "") -> HTMLResponse:
        return page(
            "Confirm your email",
            f"""<h1>Confirm your email address</h1>
<p>Press the button to finish setting up your PULSE account.</p>
<form method="post" action="/verify-email">
  <input type="hidden" name="token" value="{token}">
  <button type="submit">Confirm my address</button>
</form>
<p class="quiet">Nothing has changed yet. This page asks before acting because
mail providers follow links automatically when they scan a message.</p>""",
        )

    @app.post("/verify-email", response_class=HTMLResponse)
    async def verify_act(request: Request) -> HTMLResponse:
        form = await request.form()
        try:
            account = app.state.accounts.confirm_email(str(form.get("token", "")))
        except ApiError as exc:
            return page("Link not valid", f"<h1>That link did not work</h1><p>{exc.message}</p>", status=exc.status)
        return page(
            "Address confirmed",
            f"<h1>Thank you, {account.display_name}</h1>"
            "<p>Your email address is confirmed. Go back to PULSE on your "
            "computer - it will pick this up the next time it syncs.</p>",
        )

    @app.get("/guardian-consent", response_class=HTMLResponse)
    def consent_page(token: str = "") -> HTMLResponse:
        return page(
            "Approve a PULSE account",
            f"""<h1>Approve this account</h1>
<p>A student gave your address as their parent or guardian. Approving lets
PULSE keep a copy of their training records on this server so they can sign in
on another computer.</p>
<p>What the account holds:</p>
<ul>
  <li>Their email address, the name they chose, and the year they were born.</li>
  <li>A copy of the training and study records they create.</li>
  <li>Reports on how the application is used and where it fails - no diary
      entries, no notes, no personal details - which can be switched off in the
      application at any time.</li>
</ul>
<p>There are no leaderboards and nothing is shared with other students. Their
records on their own computer are never touched by anything you do here, and
you can withdraw approval later.</p>
<form method="post" action="/guardian-consent">
  <input type="hidden" name="token" value="{token}">
  <button type="submit">I approve this account</button>
</form>
<p class="quiet">Nothing has changed yet.</p>""",
        )

    @app.post("/guardian-consent", response_class=HTMLResponse)
    async def consent_act(request: Request) -> HTMLResponse:
        form = await request.form()
        try:
            account = app.state.accounts.grant_consent(str(form.get("token", "")))
        except ApiError as exc:
            return page("Link not valid", f"<h1>That link did not work</h1><p>{exc.message}</p>", status=exc.status)
        return page(
            "Account approved",
            f"<h1>Approved</h1><p>{account.display_name}'s account can now sync. "
            "They may need to sign in again on their computer.</p>",
        )

    @app.get("/reset-password", response_class=HTMLResponse)
    def reset_page(token: str = "") -> HTMLResponse:
        return page(
            "Reset your password",
            f"""<h1>Choose a new password</h1>
<form method="post" action="/reset-password">
  <input type="hidden" name="token" value="{token}">
  <p><label>New password<br>
    <input type="password" name="password" minlength="10" required
           style="font:inherit;padding:.6rem;border:1px solid #CBD2BF;border-radius:10px;width:100%;max-width:22rem">
  </label></p>
  <p class="quiet">At least 10 characters. A short phrase you can remember beats
  a short word you cannot.</p>
  <button type="submit">Set the new password</button>
</form>""",
        )

    @app.post("/reset-password", response_class=HTMLResponse)
    async def reset_act(request: Request) -> HTMLResponse:
        form = await request.form()
        try:
            app.state.accounts.complete_password_reset(
                str(form.get("token", "")), str(form.get("password", ""))
            )
        except ApiError as exc:
            return page("Could not reset", f"<h1>That did not work</h1><p>{exc.message}</p>", status=exc.status)
        return page(
            "Password changed",
            "<h1>Password changed</h1><p>Every computer has been signed out. "
            "Sign in to PULSE again with the new password.</p>",
        )

    # ------------------------------------------------------------ dev only

    if config.dev_mode:

        @app.get("/dev/links")
        def dev_links() -> dict[str, Any]:
            """The links that would have been emailed. Development only."""
            return {"links": app.state.sent_links[-50:]}

    # --------------------------------------------------- the phone client
    #
    # Last, so a static route can never shadow an API one. It adds no
    # endpoint of its own: the client signs in and syncs through the same
    # endpoints the desktop application uses.
    if config.serve_web_app:
        webapp.install(app)

    return app
