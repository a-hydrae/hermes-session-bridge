from __future__ import annotations

import unittest
from datetime import timedelta

from fastapi.testclient import TestClient

from apps.bridge_api_python.app import BridgeConfig, SessionVault, create_app, utc_now


API_TOKEN = "test-api-token-with-enough-length-123"
ADMIN_TOKEN = "test-admin-token-with-enough-length-123"


class BridgeApiLifecycleTest(unittest.TestCase):
    def make_client(self) -> TestClient:
        app = create_app(
            BridgeConfig(
                host="127.0.0.1",
                port=0,
                api_token=API_TOKEN,
                admin_token=ADMIN_TOKEN,
                allow_unprotected_admin=False,
            )
        )
        return TestClient(app)

    def test_pairing_and_session_lifecycle_requires_tokens(self) -> None:
        client = self.make_client()
        current_admin_token = ADMIN_TOKEN

        health = client.get("/healthz")
        self.assertEqual(health.status_code, 200)

        pairing_start = client.post(
            "/v1/pairing/start",
            json={"extensionInstallId": "ext_test", "origin": "https://github.com"},
        )
        self.assertEqual(pairing_start.status_code, 200)
        pairing = pairing_start.json()
        self.assertEqual(pairing["status"], "pending")

        unauthorized_pairings = client.get("/admin/api/pairing")
        self.assertEqual(unauthorized_pairings.status_code, 401)

        pairings = client.get(
            "/admin/api/pairing",
            headers={"authorization": f"Bearer {current_admin_token}"},
        )
        self.assertEqual(pairings.status_code, 200)
        self.assertEqual(len(pairings.json()["pairings"]), 1)

        rotate = client.post(
            "/admin/api/token/rotate",
            headers={"authorization": f"Bearer {current_admin_token}"},
        )
        self.assertEqual(rotate.status_code, 200)
        rotated_admin_token = rotate.json()["adminToken"]
        self.assertTrue(rotated_admin_token.startswith("adm_"))

        old_token_denied = client.get(
            "/admin/api/pairing",
            headers={"authorization": f"Bearer {current_admin_token}"},
        )
        self.assertEqual(old_token_denied.status_code, 401)
        current_admin_token = rotated_admin_token

        approve = client.post(
            f"/admin/api/pairing/{pairing['pairingId']}/approve",
            headers={"authorization": f"Bearer {current_admin_token}"},
        )
        self.assertEqual(approve.status_code, 200)

        complete = client.post(
            "/v1/pairing/complete",
            json={
                "pairingId": pairing["pairingId"],
                "verificationCode": pairing["verificationCode"],
                "extensionInstallId": "ext_test",
            },
        )
        self.assertEqual(complete.status_code, 200)
        extension_token = complete.json()["extensionToken"]
        self.assertTrue(extension_token.startswith("exttok_"))

        create_session = client.post(
            "/v1/sessions",
            headers={"authorization": f"Bearer {extension_token}"},
            json={
                "profile": "session_cookie",
                "origin": "https://github.com",
                "includeSubdomains": True,
                "ttlMinutes": None,
                "cookies": [
                    {
                        "name": "logged_in",
                        "value": "yes",
                        "domain": ".github.com",
                        "path": "/",
                        "secure": True,
                        "httpOnly": True,
                    }
                ],
                "source": {
                    "browser": "chrome",
                    "extensionInstallId": "ext_test",
                    "tabUrl": "https://github.com/",
                },
            },
        )
        self.assertEqual(create_session.status_code, 200)
        session_id = create_session.json()["session"]["id"]
        self.assertTrue(session_id.startswith("sess_"))

        sessions_without_token = client.get("/v1/sessions")
        self.assertEqual(sessions_without_token.status_code, 401)

        sessions = client.get(
            "/v1/sessions",
            headers={"authorization": f"Bearer {API_TOKEN}"},
        )
        self.assertEqual(sessions.status_code, 200)
        self.assertEqual(len(sessions.json()["sessions"]), 1)

        revoke = client.delete(
            f"/v1/sessions/{session_id}",
            headers={"authorization": f"Bearer {API_TOKEN}"},
        )
        self.assertEqual(revoke.status_code, 200)
        self.assertEqual(revoke.json()["status"], "revoked")

        remove = client.delete(
            f"/admin/api/sessions/{session_id}/remove",
            headers={"authorization": f"Bearer {current_admin_token}"},
        )
        self.assertEqual(remove.status_code, 200)
        self.assertEqual(remove.json(), {"sessionId": session_id, "removed": True})

    def test_hardening_defaults_and_validation_errors(self) -> None:
        client = self.make_client()

        for path in ("/docs", "/redoc", "/openapi.json"):
            self.assertEqual(client.get(path).status_code, 404)

        admin_page = client.get("/admin")
        self.assertEqual(admin_page.status_code, 200)
        self.assertEqual(admin_page.headers["x-content-type-options"], "nosniff")
        self.assertEqual(admin_page.headers["referrer-policy"], "no-referrer")
        self.assertIn("frame-ancestors 'none'", admin_page.headers["content-security-policy"])

        malformed_requests = [
            client.post("/v1/pairing/start", json={}),
            client.post("/v1/pairing/start", json={"extensionInstallId": "ext_test"}),
            client.post("/v1/pairing/complete", json={}),
            client.post("/v1/pairing/pair_missing/cancel", json={}),
            client.post(
                "/v1/sessions/sess_missing/browser/open",
                headers={"authorization": f"Bearer {API_TOKEN}"},
                json={},
            ),
        ]
        for response in malformed_requests:
            self.assertIn(response.status_code, {400, 404})
            self.assertNotEqual(response.status_code, 500)

        bad_origin = client.post(
            "/v1/pairing/start",
            json={"extensionInstallId": "ext_test", "origin": "https://exa mple.com"},
        )
        self.assertEqual(bad_origin.status_code, 400)

    def test_pairing_cancel_pending_and_role_boundaries(self) -> None:
        client = self.make_client()

        pairing = client.post(
            "/v1/pairing/start",
            json={"extensionInstallId": "ext_cancel", "origin": "https://example.com"},
        ).json()

        pending = client.get(
            "/v1/pairing/pending",
            params={"extensionInstallId": "ext_cancel", "origin": "https://example.com/path"},
        )
        self.assertEqual(pending.status_code, 200)
        self.assertEqual(pending.json()["pairing"]["pairingId"], pairing["pairingId"])

        wrong_cancel = client.post(
            f"/v1/pairing/{pairing['pairingId']}/cancel",
            json={"extensionInstallId": "other_ext"},
        )
        self.assertEqual(wrong_cancel.status_code, 404)

        cancel = client.post(
            f"/v1/pairing/{pairing['pairingId']}/cancel",
            json={"extensionInstallId": "ext_cancel"},
        )
        self.assertEqual(cancel.status_code, 200)

        removed_pending = client.get(
            "/v1/pairing/pending",
            params={"extensionInstallId": "ext_cancel", "origin": "https://example.com"},
        )
        self.assertEqual(removed_pending.status_code, 200)
        self.assertIsNone(removed_pending.json()["pairing"])

        api_on_admin = client.get(
            "/admin/api/status",
            headers={"authorization": f"Bearer {API_TOKEN}"},
        )
        self.assertEqual(api_on_admin.status_code, 401)

        admin_on_api = client.get(
            "/v1/sessions",
            headers={"authorization": f"Bearer {ADMIN_TOKEN}"},
        )
        self.assertEqual(admin_on_api.status_code, 401)

    def test_expiry_clears_secrets_and_marks_browser_closed(self) -> None:
        vault = SessionVault(default_ttl=None, max_ttl=120, repo=None)
        created = vault.create(
            {
                "profile": "session_cookie",
                "origin": "https://github.com",
                "includeSubdomains": True,
                "ttlMinutes": None,
                "cookies": [
                    {
                        "name": "logged_in",
                        "value": "yes",
                        "domain": ".github.com",
                        "path": "/",
                    }
                ],
                "source": {
                    "extensionInstallId": "ext_test",
                    "storage": {"localStorage": [{"name": "token", "value": "secret"}]},
                },
            }
        )
        session = vault.sessions[created["id"]]
        session["expiresAt"] = utc_now() - timedelta(seconds=1)
        session["browserStatus"] = "open"

        expired = vault.expire()

        self.assertEqual(expired, [created["id"]])
        self.assertEqual(session["cookies"], [])
        self.assertNotIn("storage", session["source"])
        self.assertEqual(session["browserStatus"], "closed")
        self.assertEqual(vault.list()[0]["status"], "expired")
