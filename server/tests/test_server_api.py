"""The HTTP surface, driven the way the desktop application will drive it."""

from __future__ import annotations

import re

import pytest

API = "/api/v1"
ADMIN_TOKEN = "token-for-tests-only"
PASSWORD = "a long enough pass phrase"


def register(client, *, email="sam@school.test", age=17, year=2026, **extra):
    body = {
        "email": email,
        "password": PASSWORD,
        "display_name": "Sam",
        "birth_year": year - age - 1,
        **extra,
    }
    return client.post(f"{API}/auth/register", json=body)


def links(client, purpose=None, to=None):
    found = client.get("/dev/links").json()["links"]
    if purpose:
        found = [link for link in found if link["purpose"] == purpose]
    if to:
        found = [link for link in found if link["to"] == to]
    return found


def bearer(payload):
    return {"Authorization": f"Bearer {payload['tokens']['access_token']}"}


@pytest.fixture
def verified(client, this_year):
    """A registered, email-confirmed account with its tokens."""
    body = register(client, year=this_year).json()
    token = links(client, "verify_email", "sam@school.test")[-1]["token"]
    client.post("/verify-email", data={"token": token})
    return body


class TestHealth:
    def test_it_reports_the_age_rules(self, client):
        body = client.get(f"{API}/health").json()
        assert body["status"] == "ok"
        assert body["min_age"] == 13 and body["consent_age"] == 16

    def test_security_headers_are_set(self, client):
        headers = client.get(f"{API}/health").headers
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["x-frame-options"] == "DENY"
        assert headers["referrer-policy"] == "no-referrer"


class TestRegistration:
    def test_a_student_of_seventeen_registers(self, client, this_year):
        response = register(client, year=this_year)
        assert response.status_code == 201
        assert response.json()["next_step"] == "verify_email"

    def test_a_child_of_ten_is_refused(self, client, this_year):
        response = register(client, age=10, year=this_year)
        assert response.status_code == 403
        assert response.json()["error"] == "too_young"

    def test_a_child_of_fourteen_needs_a_guardian(self, client, this_year):
        response = register(client, age=14, year=this_year)
        assert response.status_code == 422
        assert response.json()["error"] == "guardian_email_required"

    def test_a_child_of_fourteen_with_a_guardian_waits_for_approval(self, client, this_year):
        response = register(client, age=14, year=this_year, guardian_email="mum@home.test")
        assert response.status_code == 201
        assert response.json()["next_step"] == "guardian_consent"

    def test_a_duplicate_address_is_refused(self, client, this_year):
        register(client, year=this_year)
        response = register(client, email="SAM@SCHOOL.TEST", year=this_year)
        assert response.status_code == 409

    def test_an_unexpected_field_is_refused(self, client, this_year):
        response = client.post(
            f"{API}/auth/register",
            json={
                "email": "x@school.test", "password": PASSWORD, "display_name": "X",
                "birth_year": this_year - 18, "is_admin": True,
            },
        )
        assert response.status_code == 422


class TestEmailedLinks:
    """Mail scanners follow links, so a GET must never act."""

    def test_fetching_the_verify_link_does_not_verify(self, client, this_year):
        body = register(client, year=this_year).json()
        token = links(client, "verify_email")[-1]["token"]
        assert client.get(f"/verify-email?token={token}").status_code == 200
        assert client.get(f"{API}/auth/me", headers=bearer(body)).json()["email_verified"] is False

    def test_posting_the_form_verifies(self, client, this_year):
        body = register(client, year=this_year).json()
        token = links(client, "verify_email")[-1]["token"]
        assert client.post("/verify-email", data={"token": token}).status_code == 200
        assert client.get(f"{API}/auth/me", headers=bearer(body)).json()["email_verified"] is True

    def test_fetching_the_consent_link_does_not_approve(self, client, this_year):
        body = register(
            client, age=14, year=this_year, guardian_email="mum@home.test"
        ).json()
        token = links(client, "guardian_consent")[-1]["token"]
        assert client.get(f"/guardian-consent?token={token}").status_code == 200
        me = client.get(f"{API}/auth/me", headers=bearer(body)).json()
        assert me["guardian_consent_given"] is False

    def test_posting_the_consent_form_approves(self, client, this_year):
        body = register(
            client, age=14, year=this_year, guardian_email="mum@home.test"
        ).json()
        token = links(client, "guardian_consent")[-1]["token"]
        assert client.post("/guardian-consent", data={"token": token}).status_code == 200
        me = client.get(f"{API}/auth/me", headers=bearer(body)).json()
        assert me["guardian_consent_given"] is True

    def test_a_spent_link_is_refused(self, client, this_year):
        register(client, year=this_year)
        token = links(client, "verify_email")[-1]["token"]
        client.post("/verify-email", data={"token": token})
        assert client.post("/verify-email", data={"token": token}).status_code == 422

    def test_the_consent_page_says_what_is_collected(self, client, this_year):
        register(client, age=14, year=this_year, guardian_email="mum@home.test")
        token = links(client, "guardian_consent")[-1]["token"]
        page = re.sub(r"\s+", " ", client.get(f"/guardian-consent?token={token}").text)
        assert "year they were born" in page
        assert "no diary entries" in page
        assert "leaderboards" in page


class TestSigningIn:
    def test_the_right_password_returns_tokens(self, client, this_year):
        register(client, year=this_year)
        response = client.post(
            f"{API}/auth/login", json={"email": "sam@school.test", "password": PASSWORD}
        )
        assert response.status_code == 200
        assert response.json()["tokens"]["access_token"]

    def test_the_wrong_password_is_refused(self, client, this_year):
        register(client, year=this_year)
        response = client.post(
            f"{API}/auth/login", json={"email": "sam@school.test", "password": "wrong one"}
        )
        assert response.status_code == 401

    def test_an_unknown_address_answers_the_same(self, client, this_year):
        register(client, year=this_year)
        unknown = client.post(
            f"{API}/auth/login", json={"email": "ghost@school.test", "password": PASSWORD}
        )
        wrong = client.post(
            f"{API}/auth/login", json={"email": "sam@school.test", "password": "wrong one"}
        )
        assert unknown.status_code == wrong.status_code
        assert unknown.json() == wrong.json()


class TestAuthorisation:
    def test_no_token_is_refused(self, client):
        assert client.get(f"{API}/sync/pull").status_code == 401

    def test_a_forged_token_is_refused(self, client):
        response = client.get(f"{API}/sync/pull", headers={"Authorization": "Bearer rubbish"})
        assert response.status_code == 401
        assert response.json()["error"] == "token_invalid"

    def test_me_works_before_verifying(self, client, this_year):
        body = register(client, year=this_year).json()
        response = client.get(f"{API}/auth/me", headers=bearer(body))
        assert response.status_code == 200
        assert response.json()["can_sync"] is False

    def test_syncing_waits_for_a_confirmed_address(self, client, this_year):
        body = register(client, year=this_year).json()
        response = client.post(f"{API}/sync/push", json={"records": []}, headers=bearer(body))
        assert response.status_code == 403
        assert response.json()["error"] == "email_not_verified"

    def test_an_access_token_dies_with_its_session(self, client, verified):
        client.post(f"{API}/auth/refresh", json={"refresh_token": verified["tokens"]["refresh_token"]})
        response = client.get(f"{API}/auth/me", headers=bearer(verified))
        assert response.status_code == 401
        assert response.json()["error"] == "session_revoked"


class TestSync:
    RECORDS = [
        {"kind": "activity", "uuid": "u1", "payload": {"km": 5}, "updated_at": "2026-12-01T10:00:00"},
        {"kind": "activity", "uuid": "u2", "payload": {"km": 3}, "updated_at": "2026-12-01T11:00:00"},
    ]

    def test_records_push_and_pull(self, client, verified):
        auth = bearer(verified)
        pushed = client.post(
            f"{API}/sync/push", json={"records": self.RECORDS, "device_label": "Laptop"}, headers=auth
        ).json()
        assert pushed["stored"] == 2
        pulled = client.get(f"{API}/sync/pull?since=0", headers=auth).json()
        assert [r["uuid"] for r in pulled["records"]] == ["u1", "u2"]

    def test_an_unknown_kind_is_refused(self, client, verified):
        response = client.post(
            f"{API}/sync/push",
            json={"records": [{"kind": "secrets", "uuid": "x", "payload": {}, "updated_at": "2026-01-01"}]},
            headers=bearer(verified),
        )
        assert response.status_code == 422
        assert response.json()["error"] == "unknown_kind"

    def test_the_summary_counts_what_is_held(self, client, verified):
        auth = bearer(verified)
        client.post(f"{API}/sync/push", json={"records": self.RECORDS}, headers=auth)
        summary = client.get(f"{API}/sync/summary", headers=auth).json()
        assert summary["records"] == 2 and summary["by_kind"] == {"activity": 2}

    def test_the_push_answer_says_a_value_was_replaced(self, client, verified):
        """So PULSE can tell the student, rather than leaving them to look."""
        auth = bearer(verified)
        client.post(
            f"{API}/sync/push",
            json={"records": self.RECORDS, "device_label": "Laptop"},
            headers=auth,
        )
        answer = client.post(
            f"{API}/sync/push",
            json={
                "records": [
                    {
                        "kind": "activity",
                        "uuid": "u1",
                        "payload": {"km": 9},
                        "updated_at": "2026-12-09T10:00:00",
                    }
                ],
                "device_label": "School computer",
            },
            headers=auth,
        ).json()
        assert answer["replaced"] == 1
        assert [o["replaced"] for o in answer["outcomes"]] == [True]

    def test_an_ordinary_push_answer_replaces_nothing(self, client, verified):
        answer = client.post(
            f"{API}/sync/push",
            json={"records": self.RECORDS, "device_label": "Laptop"},
            headers=bearer(verified),
        ).json()
        assert answer["replaced"] == 0
        assert [o["replaced"] for o in answer["outcomes"]] == [False, False]

    def test_a_replaced_value_can_be_read_back_over_http(self, client, verified):
        """The route PULSE calls to show a student what syncing replaced."""
        auth = bearer(verified)
        client.post(
            f"{API}/sync/push",
            json={"records": self.RECORDS, "device_label": "School computer"},
            headers=auth,
        )
        # An older edit of the same record, from a different computer. It
        # loses, and the server keeps it rather than dropping it.
        client.post(
            f"{API}/sync/push",
            json={
                "records": [
                    {
                        "kind": "activity",
                        "uuid": "u1",
                        "payload": {"km": 4},
                        "updated_at": "2026-11-30T09:00:00",
                    }
                ],
                "device_label": "Home computer",
            },
            headers=auth,
        )

        response = client.get(f"{API}/sync/conflicts", headers=auth)

        assert response.status_code == 200
        kept = response.json()["conflicts"]
        assert len(kept) == 1
        assert kept[0]["uuid"] == "u1"
        assert kept[0]["payload"] == {"km": 4}
        assert kept[0]["device"] == "Home computer"
        assert kept[0]["reason"] == "older"

    def test_replaced_values_need_a_token_like_everything_else(self, client):
        assert client.get(f"{API}/sync/conflicts").status_code == 401

    def test_one_account_cannot_read_anothers_replaced_values(
        self, client, verified, this_year
    ):
        auth = bearer(verified)
        client.post(
            f"{API}/sync/push",
            json={"records": self.RECORDS, "device_label": "School computer"},
            headers=auth,
        )
        client.post(
            f"{API}/sync/push",
            json={
                "records": [
                    {
                        "kind": "activity",
                        "uuid": "u1",
                        "payload": {"km": 4},
                        "updated_at": "2026-11-30T09:00:00",
                    }
                ],
                "device_label": "Home computer",
            },
            headers=auth,
        )
        other = register(client, email="nosy@school.test", year=this_year).json()
        token = links(client, "verify_email", "nosy@school.test")[-1]["token"]
        client.post("/verify-email", data={"token": token})

        seen = client.get(f"{API}/sync/conflicts", headers=bearer(other)).json()

        assert seen["conflicts"] == []

    def test_one_account_cannot_read_another(self, client, verified, this_year):
        client.post(f"{API}/sync/push", json={"records": self.RECORDS}, headers=bearer(verified))
        other = register(client, email="other@school.test", year=this_year).json()
        token = links(client, "verify_email", "other@school.test")[-1]["token"]
        client.post("/verify-email", data={"token": token})
        pulled = client.get(f"{API}/sync/pull?since=0", headers=bearer(other)).json()
        assert pulled["records"] == []


class TestTelemetryEndpoints:
    CLIENT = {
        "install_id": "9f2c81a4bd7e4410", "app_version": "1.0.0",
        "platform": "win32", "schema_version": 12,
    }

    def test_events_are_accepted_without_an_account(self, client):
        response = client.post(
            f"{API}/telemetry/events",
            json={"client": self.CLIENT, "events": [{"kind": "app_started", "payload": {"cold_start_ms": 630}}]},
        )
        assert response.status_code == 202
        assert response.json()["recorded"] == 1

    def test_an_unknown_event_is_refused(self, client):
        response = client.post(
            f"{API}/telemetry/events",
            json={"client": self.CLIENT, "events": [{"kind": "exfiltrate", "payload": {}}]},
        )
        assert response.status_code == 422

    def test_a_stale_token_does_not_lose_the_report(self, client):
        response = client.post(
            f"{API}/telemetry/events",
            json={"client": self.CLIENT, "events": [{"kind": "app_started", "payload": {}}]},
            headers={"Authorization": "Bearer long-since-expired"},
        )
        assert response.status_code == 202

    def test_feedback_is_accepted(self, client):
        response = client.post(
            f"{API}/telemetry/feedback",
            json={"client": self.CLIENT, "message": "The charts confused me", "rating": 4,
                  "category": "confusing"},
        )
        assert response.status_code == 201

    def test_an_install_can_erase_what_it_sent(self, client):
        client.post(
            f"{API}/telemetry/events",
            json={"client": self.CLIENT, "events": [{"kind": "app_started", "payload": {}}]},
        )
        response = client.post(
            f"{API}/telemetry/forget", json={"install_id": self.CLIENT["install_id"]}
        )
        assert response.json()["removed"] == 1


class TestAdmin:
    def test_the_digest_needs_a_token(self, client):
        assert client.get(f"{API}/admin/digest").status_code == 403

    def test_a_wrong_token_is_refused(self, client):
        response = client.get(f"{API}/admin/digest", headers={"X-Admin-Token": "guess"})
        assert response.status_code == 403

    def test_the_digest_reports_what_came_in(self, client):
        client.post(
            f"{API}/telemetry/feedback",
            json={
                "client": {"install_id": "9f2c81a4bd7e4410", "app_version": "1.0.0", "platform": "win32"},
                "message": "Please add a dark theme", "rating": 5,
            },
        )
        digest = client.get(
            f"{API}/admin/digest", headers={"X-Admin-Token": ADMIN_TOKEN}
        ).json()
        assert digest["feedback_waiting"] == 1
        assert digest["feedback"][0]["message"] == "Please add a dark theme"
