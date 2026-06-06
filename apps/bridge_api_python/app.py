from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from ipaddress import ip_address
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import Depends, FastAPI, Header, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from playwright.async_api import async_playwright


class BridgeError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


@dataclass
class BridgeConfig:
    host: str = "0.0.0.0"
    port: int = 8080
    max_ttl_minutes: int = 120
    default_ttl_minutes: int | None = None
    session_database_path: str | None = None
    api_token: str | None = None
    admin_token: str | None = None
    allow_unprotected_admin: bool = False
    cors_allowed_origins: tuple[str, ...] = ("*",)
    enable_docs: bool = False


def load_config(env: dict[str, str] = os.environ) -> BridgeConfig:
    default_ttl = env.get("BRIDGE_DEFAULT_TTL_MINUTES")
    cors_allowed_origins = tuple(
        origin.strip()
        for origin in env.get("BRIDGE_CORS_ALLOWED_ORIGINS", "*").split(",")
        if origin.strip()
    ) or ("*",)
    return BridgeConfig(
        host=env.get("BRIDGE_HOST", "0.0.0.0"),
        port=int(env.get("BRIDGE_PORT", "8080")),
        max_ttl_minutes=int(env.get("BRIDGE_MAX_TTL_MINUTES", "120")),
        default_ttl_minutes=None if default_ttl in (None, "") else int(default_ttl),
        session_database_path=env.get("BRIDGE_SESSION_DATABASE_PATH"),
        api_token=env.get("BRIDGE_API_TOKEN"),
        admin_token=env.get("BRIDGE_ADMIN_TOKEN"),
        allow_unprotected_admin=env.get("BRIDGE_ALLOW_UNPROTECTED_ADMIN") == "true",
        cors_allowed_origins=cors_allowed_origins,
        enable_docs=env.get("BRIDGE_ENABLE_DOCS") == "true",
    )


def assert_secure_config(config: BridgeConfig) -> None:
    errors: list[str] = []
    if not usable_secret(config.api_token):
        errors.append("BRIDGE_API_TOKEN must be set to a non-default secret.")
    if not config.allow_unprotected_admin and not usable_secret(config.admin_token):
        errors.append(
            "BRIDGE_ADMIN_TOKEN must be set to a non-default secret, or "
            "BRIDGE_ALLOW_UNPROTECTED_ADMIN=true must be explicitly configured for local-only development."
        )
    if errors:
        raise RuntimeError("Insecure Bridge API configuration:\n- " + "\n- ".join(errors))


def usable_secret(value: str | None) -> bool:
    if not value or len(value.strip()) < 24:
        return False
    normalized = value.strip().lower()
    return not any(
        bad in normalized
        for bad in (
            "change-me",
            "changeme",
            "change-me-local-api-token",
            "change-me-local-admin-token",
            "default",
            "password",
            "secret",
        )
    )


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime | None) -> str | None:
    return None if dt is None else dt.isoformat().replace("+00:00", "Z")


def parse_dt(value: str | None) -> datetime | None:
    return None if not value else datetime.fromisoformat(value.replace("Z", "+00:00"))


def api_error(code: str, message: str) -> dict[str, Any]:
    return {"error": {"code": code, "message": message}}


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def origin_of(url: str) -> str:
    if not isinstance(url, str) or not url.strip() or any(char.isspace() for char in url):
        raise BridgeError(400, "VALIDATION_ERROR", "Invalid origin URL.")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc or not parsed.hostname:
        raise BridgeError(400, "VALIDATION_ERROR", "Invalid origin URL.")
    if parsed.username or parsed.password:
        raise BridgeError(400, "VALIDATION_ERROR", "Invalid origin URL.")
    hostname = parsed.hostname.rstrip(".")
    if not valid_hostname(hostname):
        raise BridgeError(400, "VALIDATION_ERROR", "Invalid origin URL.")
    port = f":{parsed.port}" if parsed.port else ""
    return f"{parsed.scheme}://{hostname}{port}"


HOSTNAME_RE = re.compile(r"^[A-Za-z0-9.-]+$")


def valid_hostname(hostname: str) -> bool:
    if not hostname or len(hostname) > 253 or not HOSTNAME_RE.fullmatch(hostname):
        return False
    try:
        ip_address(hostname)
        return True
    except ValueError:
        pass
    labels = hostname.split(".")
    return all(0 < len(label) <= 63 and not label.startswith("-") and not label.endswith("-") for label in labels)


def required_str(body: dict[str, Any], field: str) -> str:
    value = body.get(field)
    if not isinstance(value, str) or not value.strip():
        raise BridgeError(400, "VALIDATION_ERROR", f"{field} is required.")
    return value


def required_dict(body: dict[str, Any], field: str) -> dict[str, Any]:
    value = body.get(field)
    if not isinstance(value, dict):
        raise BridgeError(400, "VALIDATION_ERROR", f"{field} is required.")
    return value


def public_pairing(challenge: dict[str, Any]) -> dict[str, Any]:
    return {
        "pairingId": challenge["pairingId"],
        "verificationCode": challenge["verificationCode"],
        "status": challenge["status"],
        "extensionInstallId": challenge["extensionInstallId"],
        "origin": challenge["origin"],
        "expiresAt": iso(challenge["expiresAt"]),
    }


def session_status(session: dict[str, Any]) -> str:
    now = utc_now()
    if session.get("revokedAt"):
        return "revoked"
    if session.get("expiresAt") and session["expiresAt"] <= now:
        return "expired"
    return "active"


def public_session(session: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": session["id"],
        "profile": session["profile"],
        "riskLevel": session["riskLevel"],
        "origin": session["origin"],
        "cookieDomains": session["cookieDomains"],
        "includeSubdomains": session["includeSubdomains"],
        "createdAt": iso(session["createdAt"]),
        "expiresAt": iso(session["expiresAt"]),
        "revokedAt": iso(session["revokedAt"]),
        "status": session_status(session),
        "browserStatus": session["browserStatus"],
    }


class SqliteRepository:
    def __init__(self, path: str) -> None:
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.exec(
            """
            CREATE TABLE IF NOT EXISTS sessions (
              id TEXT PRIMARY KEY,
              nonce TEXT NOT NULL,
              ciphertext TEXT NOT NULL,
              updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS extension_credentials (
              token_hash TEXT PRIMARY KEY,
              extension_install_id TEXT NOT NULL,
              created_at TEXT NOT NULL,
              revoked_at TEXT,
              updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS admin_tokens (
              id TEXT PRIMARY KEY CHECK (id = 'current'),
              token_hash TEXT NOT NULL,
              created_at TEXT NOT NULL
            );
            """
        )

    def exec(self, script: str, args: tuple[Any, ...] | None = None) -> list[sqlite3.Row]:
        with sqlite3.connect(self.path) as conn:
            conn.row_factory = sqlite3.Row
            if args is not None:
                cur = conn.execute(script, args)
                conn.commit()
                return list(cur.fetchall())
            conn.executescript(script)
            conn.commit()
            return []

    def load_sessions(self) -> list[dict[str, Any]]:
        rows = self.exec("SELECT id, nonce, ciphertext FROM sessions;", ())
        output: list[dict[str, Any]] = []
        for row in rows:
            try:
                output.append(deserialize_session(decrypt_session(dict(row))))
            except Exception:
                continue
        return output

    def save_session(self, session: dict[str, Any]) -> None:
        encrypted = encrypt_session(session)
        self.exec(
            """
            INSERT INTO sessions (id, nonce, ciphertext, updated_at)
            VALUES (?, ?, ?, datetime('now'))
            ON CONFLICT(id) DO UPDATE SET
              nonce = excluded.nonce,
              ciphertext = excluded.ciphertext,
              updated_at = excluded.updated_at;
            """,
            (session["id"], encrypted["nonce"], encrypted["ciphertext"]),
        )

    def delete_session(self, session_id: str) -> None:
        self.exec("DELETE FROM sessions WHERE id = ?;", (session_id,))

    def load_credentials(self) -> list[dict[str, Any]]:
        rows = self.exec(
            "SELECT token_hash, extension_install_id, created_at, revoked_at FROM extension_credentials;",
            (),
        )
        return [
            {
                "token": "sha256:" + row["token_hash"],
                "extensionInstallId": row["extension_install_id"],
                "createdAt": parse_dt(row["created_at"]),
                "revokedAt": parse_dt(row["revoked_at"]),
            }
            for row in rows
        ]

    def save_credential(self, credential: dict[str, Any]) -> None:
        raw_hash = credential["token"][7:] if credential["token"].startswith("sha256:") else token_hash(credential["token"])
        self.exec(
            """
            INSERT INTO extension_credentials (token_hash, extension_install_id, created_at, revoked_at, updated_at)
            VALUES (?, ?, ?, ?, datetime('now'))
            ON CONFLICT(token_hash) DO UPDATE SET
              extension_install_id = excluded.extension_install_id,
              created_at = excluded.created_at,
              revoked_at = excluded.revoked_at,
              updated_at = excluded.updated_at;
            """,
            (raw_hash, credential["extensionInstallId"], iso(credential["createdAt"]), iso(credential["revokedAt"])),
        )

    def load_admin_token_hash(self) -> str | None:
        rows = self.exec("SELECT token_hash FROM admin_tokens WHERE id = 'current' LIMIT 1;", ())
        return rows[0]["token_hash"] if rows else None

    def save_admin_token_hash(self, admin_token_hash: str) -> None:
        self.exec(
            """
            INSERT INTO admin_tokens (id, token_hash, created_at)
            VALUES ('current', ?, datetime('now'))
            ON CONFLICT(id) DO UPDATE SET token_hash = excluded.token_hash, created_at = excluded.created_at;
            """,
            (admin_token_hash,),
        )


def session_key(session_id: str) -> bytes:
    return hashlib.sha256(session_id.encode()).digest()


def encrypt_session(session: dict[str, Any]) -> dict[str, str]:
    nonce = secrets.token_bytes(12)
    plaintext = json.dumps(serialize_session(session), separators=(",", ":")).encode()
    ciphertext = AESGCM(session_key(session["id"])).encrypt(nonce, plaintext, None)
    return {
        "nonce": base64.urlsafe_b64encode(nonce).decode(),
        "ciphertext": base64.urlsafe_b64encode(ciphertext).decode(),
    }


def decrypt_session(row: dict[str, str]) -> dict[str, Any]:
    nonce = base64.urlsafe_b64decode(row["nonce"])
    ciphertext = base64.urlsafe_b64decode(row["ciphertext"])
    plaintext = AESGCM(session_key(row["id"])).decrypt(nonce, ciphertext, None)
    return json.loads(plaintext.decode())


def serialize_session(session: dict[str, Any]) -> dict[str, Any]:
    output = dict(session)
    output["createdAt"] = iso(output["createdAt"])
    output["expiresAt"] = iso(output["expiresAt"])
    output["revokedAt"] = iso(output["revokedAt"])
    return output


def deserialize_session(session: dict[str, Any]) -> dict[str, Any]:
    output = dict(session)
    output["createdAt"] = parse_dt(output["createdAt"])
    output["expiresAt"] = parse_dt(output["expiresAt"])
    output["revokedAt"] = parse_dt(output["revokedAt"])
    return output


class AdminTokenStore:
    def __init__(self, bootstrap_token: str | None, allow_unprotected: bool, repo: SqliteRepository | None) -> None:
        rotated = repo.load_admin_token_hash() if repo else None
        self.repo = repo
        self.allow_unprotected = allow_unprotected
        self.current_hash = rotated or (token_hash(bootstrap_token) if bootstrap_token else None)
        self.source = "rotated" if rotated else "bootstrap" if bootstrap_token else "unprotected" if allow_unprotected else "missing"

    def verify(self, token: str | None) -> None:
        if self.allow_unprotected:
            return
        if not token or not self.current_hash or not secrets.compare_digest(token_hash(token), self.current_hash):
            raise BridgeError(401, "UNAUTHORIZED", "Invalid Bridge admin token.")

    def rotate(self) -> dict[str, Any]:
        admin_token = "adm_" + secrets.token_urlsafe(32)
        self.current_hash = token_hash(admin_token)
        self.source = "rotated"
        if self.repo:
            self.repo.save_admin_token_hash(self.current_hash)
        return {"adminToken": admin_token, "tokenSource": "rotated", "rotatedAt": iso(utc_now())}

    def status(self) -> dict[str, Any]:
        return {"configured": self.allow_unprotected or bool(self.current_hash), "source": self.source}


class PairingStore:
    def __init__(self, repo: SqliteRepository | None) -> None:
        self.repo = repo
        self.challenges: dict[str, dict[str, Any]] = {}
        self.credentials: dict[str, dict[str, Any]] = {}
        self.listeners: dict[str, set[asyncio.Queue[dict[str, Any]]]] = {}
        for credential in repo.load_credentials() if repo else []:
            self.credentials[token_lookup_key(credential["token"])] = credential

    def start(self, extension_install_id: str, origin: str) -> dict[str, Any]:
        existing = self.find_pending(extension_install_id, origin)
        if existing:
            existing["verificationCode"] = new_code()
            existing["expiresAt"] = datetime.fromtimestamp(time.time() + 300, timezone.utc)
            self.emit(existing)
            return existing
        challenge = {
            "pairingId": "pair_" + secrets.token_urlsafe(12),
            "verificationCode": new_code(),
            "expiresAt": datetime.fromtimestamp(time.time() + 300, timezone.utc),
            "status": "pending",
            "extensionInstallId": extension_install_id,
            "origin": origin_of(origin),
        }
        self.challenges[challenge["pairingId"]] = challenge
        return challenge

    def list(self) -> list[dict[str, Any]]:
        self.expire()
        return list(self.challenges.values())

    def find_pending(self, extension_install_id: str, origin: str) -> dict[str, Any] | None:
        self.expire()
        normalized = origin_of(origin)
        for challenge in self.challenges.values():
            if (
                challenge["status"] == "pending"
                and challenge["extensionInstallId"] == extension_install_id
                and challenge["origin"] == normalized
            ):
                return challenge
        return None

    def approve(self, pairing_id: str) -> dict[str, Any]:
        challenge = self.live(pairing_id)
        challenge["status"] = "approved"
        self.emit(challenge)
        return challenge

    def deny(self, pairing_id: str) -> dict[str, Any]:
        challenge = self.live(pairing_id)
        challenge["status"] = "denied"
        self.emit(challenge)
        return challenge

    def remove(self, pairing_id: str) -> None:
        challenge = self.live(pairing_id)
        if challenge["status"] == "pending":
            challenge["status"] = "denied"
            self.emit(challenge)
        self.challenges.pop(pairing_id, None)
        self.listeners.pop(pairing_id, None)

    def cancel(self, pairing_id: str, extension_install_id: str) -> None:
        challenge = self.live(pairing_id)
        if challenge["extensionInstallId"] != extension_install_id:
            raise BridgeError(404, "NOT_FOUND", "Pairing challenge not found.")
        self.challenges.pop(pairing_id, None)
        self.emit({**challenge, "status": "denied"})

    def complete(self, pairing_id: str, verification_code: str, extension_install_id: str) -> dict[str, Any]:
        challenge = self.challenges.get(pairing_id)
        if not challenge or challenge["expiresAt"] <= utc_now():
            raise BridgeError(410, "PAIRING_EXPIRED", "Pairing challenge expired.")
        if challenge["verificationCode"] != verification_code:
            raise BridgeError(401, "UNAUTHORIZED", "Invalid pairing code.")
        if challenge["status"] == "denied":
            raise BridgeError(401, "PAIRING_DENIED", "Pairing request denied.")
        if challenge["status"] != "approved":
            raise BridgeError(409, "PAIRING_PENDING", "Pairing request is waiting for approval.")
        self.challenges.pop(pairing_id, None)
        credential = {
            "token": "exttok_" + secrets.token_urlsafe(24),
            "extensionInstallId": extension_install_id,
            "createdAt": utc_now(),
            "revokedAt": None,
        }
        self.credentials[token_lookup_key(credential["token"])] = credential
        if self.repo:
            self.repo.save_credential(credential)
        return credential

    def verify_extension_token(self, token: str | None) -> dict[str, Any]:
        if not token:
            raise BridgeError(401, "UNAUTHORIZED", "Missing extension token.")
        credential = self.credentials.get(token_lookup_key(token))
        if not credential or credential.get("revokedAt"):
            raise BridgeError(401, "UNAUTHORIZED", "Invalid extension token.")
        return credential

    def subscribe(self, pairing_id: str) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self.listeners.setdefault(pairing_id, set()).add(queue)
        if pairing_id in self.challenges:
            queue.put_nowait(self.challenges[pairing_id])
        return queue

    def unsubscribe(self, pairing_id: str, queue: asyncio.Queue[dict[str, Any]]) -> None:
        listeners = self.listeners.get(pairing_id)
        if listeners:
            listeners.discard(queue)
        if listeners is not None and not listeners:
            self.listeners.pop(pairing_id, None)

    def emit(self, challenge: dict[str, Any]) -> None:
        for queue in self.listeners.get(challenge["pairingId"], set()):
            queue.put_nowait(challenge)

    def live(self, pairing_id: str) -> dict[str, Any]:
        challenge = self.challenges.get(pairing_id)
        if not challenge or challenge["expiresAt"] <= utc_now():
            raise BridgeError(410, "PAIRING_EXPIRED", "Pairing challenge expired.")
        return challenge

    def expire(self) -> None:
        now = utc_now()
        for pairing_id, challenge in list(self.challenges.items()):
            if challenge["expiresAt"] <= now:
                self.challenges.pop(pairing_id, None)
                self.emit(challenge)


def token_lookup_key(token: str) -> str:
    return token if token.startswith("sha256:") else "sha256:" + token_hash(token)


def new_code() -> str:
    return str(secrets.randbelow(900000) + 100000)


class SessionVault:
    def __init__(self, default_ttl: int | None, max_ttl: int, repo: SqliteRepository | None) -> None:
        self.default_ttl = default_ttl
        self.max_ttl = max_ttl
        self.repo = repo
        self.sessions = {session["id"]: session for session in repo.load_sessions()} if repo else {}

    def create(self, body: dict[str, Any]) -> dict[str, Any]:
        if body.get("profile") != "session_cookie":
            raise BridgeError(400, "PROFILE_UNSUPPORTED", "Only session_cookie is supported in v0.")
        cookies = body.get("cookies")
        if not isinstance(cookies, list) or not cookies:
            raise BridgeError(400, "VALIDATION_ERROR", "At least one cookie is required.")
        now = utc_now()
        ttl = body.get("ttlMinutes", self.default_ttl)
        expires_at = None
        if ttl:
            if ttl < 60:
                raise BridgeError(400, "VALIDATION_ERROR", "TTL must be at least 60 minutes when enabled.")
            expires_at = datetime.fromtimestamp(time.time() + min(ttl, self.max_ttl) * 60, timezone.utc)
        session = {
            "id": "sess_" + secrets.token_urlsafe(12),
            "profile": "session_cookie",
            "riskLevel": "dangerous",
            "origin": origin_of(required_str(body, "origin")),
            "cookieDomains": sorted({cookie.get("domain", "") for cookie in cookies if isinstance(cookie, dict)}),
            "includeSubdomains": bool(body.get("includeSubdomains")),
            "createdAt": now,
            "expiresAt": expires_at,
            "revokedAt": None,
            "browserStatus": "closed",
            "source": body.get("source", {}),
            "cookies": cookies,
        }
        self.sessions[session["id"]] = session
        if self.repo:
            self.repo.save_session(session)
        return public_session(session)

    def list(self) -> list[dict[str, Any]]:
        self.expire()
        return [public_session(session) for session in self.sessions.values()]

    def list_by_extension(self, extension_install_id: str) -> list[dict[str, Any]]:
        self.expire()
        return [
            public_session(session)
            for session in self.sessions.values()
            if session.get("source", {}).get("extensionInstallId") == extension_install_id
        ]

    def get_active(self, session_id: str) -> dict[str, Any]:
        self.expire()
        session = self.sessions.get(session_id)
        if not session:
            raise BridgeError(404, "NOT_FOUND", "Session not found.")
        if session.get("revokedAt"):
            raise BridgeError(410, "SESSION_REVOKED", "Session has been revoked.")
        if session.get("expiresAt") and session["expiresAt"] <= utc_now():
            raise BridgeError(410, "SESSION_EXPIRED", "Session has expired.")
        return session

    def revoke(self, session_id: str) -> dict[str, Any]:
        session = self.sessions.get(session_id)
        if not session:
            raise BridgeError(404, "NOT_FOUND", "Session not found.")
        session["revokedAt"] = session.get("revokedAt") or utc_now()
        session["cookies"] = []
        session.setdefault("source", {}).pop("storage", None)
        session["browserStatus"] = "closed"
        if self.repo:
            self.repo.save_session(session)
        return public_session(session)

    def revoke_by_extension(self, session_id: str, extension_install_id: str) -> dict[str, Any]:
        session = self.sessions.get(session_id)
        if not session or session.get("source", {}).get("extensionInstallId") != extension_install_id:
            raise BridgeError(404, "NOT_FOUND", "Session not found.")
        return self.revoke(session_id)

    def remove(self, session_id: str) -> dict[str, Any]:
        if session_id not in self.sessions:
            raise BridgeError(404, "NOT_FOUND", "Session not found.")
        self.revoke(session_id)
        self.sessions.pop(session_id, None)
        if self.repo:
            self.repo.delete_session(session_id)
        return {"sessionId": session_id, "removed": True}

    def set_browser_status(self, session_id: str, status: str) -> dict[str, Any]:
        session = self.get_active(session_id)
        session["browserStatus"] = status
        if self.repo:
            self.repo.save_session(session)
        return public_session(session)

    def expire(self) -> list[str]:
        expired: list[str] = []
        for session in self.sessions.values():
            if not session.get("revokedAt") and session.get("expiresAt") and session["expiresAt"] <= utc_now():
                should_close_runtime = session.get("browserStatus") != "closed"
                if should_close_runtime:
                    expired.append(session["id"])
                session["cookies"] = []
                session.setdefault("source", {}).pop("storage", None)
                session["browserStatus"] = "closed"
                if self.repo:
                    self.repo.save_session(session)
        return expired


class BrowserRuntime:
    def __init__(self) -> None:
        self.playwright = None
        self.browser = None
        self.sessions: dict[str, dict[str, Any]] = {}

    async def close_all(self) -> None:
        for session_id in list(self.sessions):
            await self.close(session_id)
        if self.browser:
            await self.browser.close()
        if self.playwright:
            await self.playwright.stop()
        self.browser = None
        self.playwright = None

    async def get_browser(self):
        if not self.playwright:
            self.playwright = await async_playwright().start()
        if not self.browser or not self.browser.is_connected():
            self.browser = await self.playwright.chromium.launch(headless=True, args=["--disable-dev-shm-usage"])
        return self.browser

    async def open(self, session: dict[str, Any], url: str) -> dict[str, str]:
        assert_in_scope(session, url)
        await self.close(session["id"])
        browser = await self.get_browser()
        fingerprint = session.get("source", {}).get("fingerprint") or {}
        context = await browser.new_context(
            user_agent=fingerprint.get("userAgent"),
            viewport=fingerprint.get("viewport") or {"width": 1365, "height": 900},
            locale=fingerprint.get("language"),
            timezone_id=fingerprint.get("timezone"),
            ignore_https_errors=False,
        )
        await context.add_cookies([to_playwright_cookie(cookie, session["origin"]) for cookie in session["cookies"]])
        page = await context.new_page()
        await restore_storage(page, session["origin"], session.get("source", {}).get("storage"))
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        self.sessions[session["id"]] = {"context": context, "page": page}
        return {"currentUrl": page.url}

    async def navigate(self, session: dict[str, Any], url: str) -> dict[str, str]:
        assert_in_scope(session, url)
        runtime = self.runtime(session["id"])
        await runtime["page"].goto(url, wait_until="domcontentloaded", timeout=30000)
        return {"currentUrl": runtime["page"].url}

    async def get_page(self, session: dict[str, Any]) -> dict[str, Any]:
        page = self.runtime(session["id"])["page"]
        await page.wait_for_load_state("domcontentloaded", timeout=10000)
        return await page.evaluate(
            """() => {
              const selector = ["a[href]","button","input","textarea","select","[role='button']","[role='link']","[role='checkbox']","[role='menuitem']","[contenteditable='true']"].join(",");
              const elements = [];
              let index = 0;
              for (const element of Array.from(document.querySelectorAll(selector))) {
                const style = window.getComputedStyle(element);
                const rect = element.getBoundingClientRect();
                if (style.visibility === "hidden" || style.display === "none" || rect.width <= 0 || rect.height <= 0) continue;
                const id = `el_${++index}`;
                element.setAttribute("data-hsb-id", id);
                const tag = element.tagName.toLowerCase();
                const role = element.getAttribute("role") || (tag === "a" ? "link" : tag === "select" ? "combobox" : tag === "textarea" ? "textbox" : tag === "input" ? (element.type || "textbox") : tag);
                const name = (element.getAttribute("aria-label") || element.getAttribute("title") || element.placeholder || element.value || element.innerText || element.textContent || tag).replace(/\\s+/g, " ").trim().slice(0, 200);
                elements.push({ id, role, name, selectorHint: `[data-hsb-id="${id}"]` });
              }
              return { url: window.location.href, title: document.title, text: document.body?.innerText?.slice(0, 80000) || "", elements };
            }"""
        )

    async def action(self, session: dict[str, Any], body: dict[str, Any]) -> dict[str, bool]:
        page = self.runtime(session["id"])["page"]
        action_type = body.get("type")
        target = body.get("target") if isinstance(body.get("target"), dict) else {}
        selector = target.get("selector") or element_selector(target.get("elementId"))
        if action_type in ("click", "type", "select") and not selector:
            raise BridgeError(400, "VALIDATION_ERROR", "Action target is required.")
        if action_type == "click":
            await page.locator(selector).first.click(timeout=15000)
        elif action_type == "type":
            await page.locator(selector).first.fill(body.get("text", ""), timeout=15000)
        elif action_type == "press":
            if not body.get("key"):
                raise BridgeError(400, "VALIDATION_ERROR", "Key is required for press action.")
            await page.keyboard.press(body["key"])
        elif action_type == "select":
            await page.locator(selector).first.select_option(body.get("value"), timeout=15000)
        else:
            raise BridgeError(400, "VALIDATION_ERROR", f"Unsupported action type: {action_type}")
        try:
            await page.wait_for_load_state("domcontentloaded", timeout=10000)
        except Exception:
            pass
        assert_in_scope(session, page.url)
        return {"ok": True}

    async def screenshot(self, session: dict[str, Any]) -> dict[str, str]:
        page = self.runtime(session["id"])["page"]
        await page.screenshot(type="png", full_page=False)
        return {"mimeType": "image/png", "dataRef": f"shot_{session['id']}_{int(time.time() * 1000)}"}

    async def close(self, session_id: str) -> None:
        runtime = self.sessions.pop(session_id, None)
        if runtime:
            await runtime["context"].close()

    def runtime(self, session_id: str) -> dict[str, Any]:
        if session_id not in self.sessions:
            raise BridgeError(409, "BROWSER_NOT_OPEN", "Browser is not open for this session.")
        return self.sessions[session_id]


def to_playwright_cookie(cookie: dict[str, Any], origin: str) -> dict[str, Any]:
    same_site = {"Strict": "Strict", "strict": "Strict", "Lax": "Lax", "lax": "Lax", "None": "None", "no_restriction": "None"}.get(cookie.get("sameSite"))
    output = {
        "name": cookie["name"],
        "value": cookie["value"],
        "domain": cookie.get("domain"),
        "path": cookie.get("path") or "/",
        "expires": cookie.get("expirationDate") if cookie.get("expirationDate", 0) > 0 else -1,
        "httpOnly": bool(cookie.get("httpOnly")),
        "secure": bool(cookie.get("secure")),
    }
    if same_site:
        output["sameSite"] = same_site
    if not output.get("domain"):
        output.pop("domain", None)
        output["url"] = origin
    return output


async def restore_storage(page, origin: str, storage: dict[str, Any] | None) -> None:
    if not storage:
        return
    await page.goto(origin, wait_until="domcontentloaded", timeout=30000)
    await page.evaluate(
        """(snapshot) => {
          for (const [key, value] of Object.entries(snapshot.localStorage || {})) window.localStorage.setItem(key, value);
          for (const [key, value] of Object.entries(snapshot.sessionStorage || {})) window.sessionStorage.setItem(key, value);
        }""",
        storage,
    )


def element_selector(element_id: str | None) -> str | None:
    if not element_id:
        return None
    escaped = element_id.replace('"', '\\"').replace("\\", "\\\\")
    return f'[data-hsb-id="{escaped}"]'


def assert_in_scope(session: dict[str, Any], url: str) -> None:
    target = urlparse(url)
    origin = urlparse(session["origin"])
    if target.scheme == origin.scheme and target.netloc == origin.netloc:
        return
    if session.get("includeSubdomains") and target.hostname and origin.hostname:
        if target.hostname == origin.hostname or target.hostname.endswith("." + origin.hostname):
            return
    raise BridgeError(403, "ORIGIN_SCOPE_DENIED", "Target URL is outside session origin.")


def create_app(config: BridgeConfig | None = None) -> FastAPI:
    config = config or load_config()
    assert_secure_config(config)
    repo = SqliteRepository(config.session_database_path) if config.session_database_path else None
    pairings = PairingStore(repo)
    vault = SessionVault(config.default_ttl_minutes, config.max_ttl_minutes, repo)
    admin_tokens = AdminTokenStore(config.admin_token, config.allow_unprotected_admin, repo)
    browser = BrowserRuntime()
    ttl_tasks: dict[str, asyncio.Task] = {}

    def cancel_ttl_timer(session_id: str) -> None:
        task = ttl_tasks.pop(session_id, None)
        if task:
            task.cancel()

    async def close_expired_sessions() -> None:
        for session_id in vault.expire():
            cancel_ttl_timer(session_id)
            await browser.close(session_id)

    def schedule_ttl_timer(session: dict[str, Any]) -> None:
        expires_at = session.get("expiresAt")
        if isinstance(expires_at, str):
            expires_at = parse_dt(expires_at)
        if not expires_at or session.get("revokedAt"):
            return
        cancel_ttl_timer(session["id"])

        async def expire_later(session_id: str, expected_expires_at: datetime) -> None:
            try:
                delay = max(0.0, (expected_expires_at - utc_now()).total_seconds())
                await asyncio.sleep(delay)
                stored = vault.sessions.get(session_id)
                if stored and not stored.get("revokedAt") and stored.get("expiresAt") == expected_expires_at:
                    await browser.close(session_id)
                    vault.expire()
            except asyncio.CancelledError:
                return
            finally:
                ttl_tasks.pop(session_id, None)

        ttl_tasks[session["id"]] = asyncio.create_task(expire_later(session["id"], expires_at))

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await close_expired_sessions()
        for session in vault.sessions.values():
            schedule_ttl_timer(session)
        try:
            yield
        finally:
            for task in ttl_tasks.values():
                task.cancel()
            ttl_tasks.clear()
            await browser.close_all()

    app = FastAPI(
        lifespan=lifespan,
        docs_url="/docs" if config.enable_docs else None,
        redoc_url="/redoc" if config.enable_docs else None,
        openapi_url="/openapi.json" if config.enable_docs else None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(config.cors_allowed_origins),
        allow_credentials=False,
        allow_methods=["DELETE", "GET", "OPTIONS", "POST"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        if request.url.path in ("/", "/admin"):
            response.headers.setdefault("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'")
        return response

    @app.exception_handler(BridgeError)
    async def bridge_error_handler(_request: Request, exc: BridgeError):
        return JSONResponse(status_code=exc.status_code, content=api_error(exc.code, exc.message))

    @app.exception_handler(Exception)
    async def generic_error_handler(_request: Request, _exc: Exception):
        return JSONResponse(status_code=500, content=api_error("VALIDATION_ERROR", "Unexpected bridge error."))

    async def api_auth(authorization: str | None = Header(default=None)) -> None:
        if authorization != f"Bearer {config.api_token}":
            raise BridgeError(401, "UNAUTHORIZED", "Invalid Bridge API token.")

    async def admin_auth(authorization: str | None = Header(default=None)) -> None:
        token = authorization.split(" ", 1)[1] if authorization and authorization.lower().startswith("bearer ") else None
        admin_tokens.verify(token)

    async def extension_auth(authorization: str | None = Header(default=None)) -> dict[str, Any]:
        token = authorization.split(" ", 1)[1] if authorization and authorization.lower().startswith("bearer ") else None
        return pairings.verify_extension_token(token)

    @app.get("/healthz")
    async def healthz():
        return {"ok": True, "service": "hermes-session-bridge"}

    @app.get("/")
    @app.get("/admin")
    async def admin_page():
        return HTMLResponse("<!doctype html><title>Hermes Session Bridge Admin</title><h1>Hermes Session Bridge</h1>")

    @app.get("/admin/api/status")
    async def admin_status(_=Depends(admin_auth)):
        return {"admin": admin_tokens.status()}

    @app.post("/admin/api/token/rotate")
    async def rotate_admin(_=Depends(admin_auth)):
        return admin_tokens.rotate()

    @app.get("/admin/api/pairing")
    async def admin_pairing(_=Depends(admin_auth)):
        return {"pairings": [public_pairing(challenge) for challenge in pairings.list()]}

    @app.post("/admin/api/pairing/{pairing_id}/approve")
    async def approve(pairing_id: str, _=Depends(admin_auth)):
        return {"pairing": public_pairing(pairings.approve(pairing_id))}

    @app.post("/admin/api/pairing/{pairing_id}/deny")
    async def deny(pairing_id: str, _=Depends(admin_auth)):
        return {"pairing": public_pairing(pairings.deny(pairing_id))}

    @app.delete("/admin/api/pairing/{pairing_id}")
    async def remove_pairing(pairing_id: str, _=Depends(admin_auth)):
        pairings.remove(pairing_id)
        return {"pairingId": pairing_id, "removed": True}

    @app.get("/admin/api/sessions")
    async def admin_sessions(_=Depends(admin_auth)):
        await close_expired_sessions()
        return {"sessions": vault.list()}

    @app.delete("/admin/api/sessions/{session_id}")
    async def admin_revoke_session(session_id: str, _=Depends(admin_auth)):
        cancel_ttl_timer(session_id)
        await browser.close(session_id)
        session = vault.revoke(session_id)
        return {"sessionId": session["id"], "status": session["status"]}

    @app.delete("/admin/api/sessions/{session_id}/remove")
    async def admin_remove_session(session_id: str, _=Depends(admin_auth)):
        cancel_ttl_timer(session_id)
        await browser.close(session_id)
        return vault.remove(session_id)

    @app.post("/v1/pairing/start")
    async def start_pairing(body: dict[str, Any]):
        return public_pairing(pairings.start(required_str(body, "extensionInstallId"), required_str(body, "origin")))

    @app.get("/v1/pairing/pending")
    async def pending_pairing(extensionInstallId: str, origin: str):
        challenge = pairings.find_pending(extensionInstallId, origin)
        return {"pairing": public_pairing(challenge) if challenge else None}

    @app.post("/v1/pairing/{pairing_id}/cancel")
    async def cancel_pairing(pairing_id: str, body: dict[str, Any]):
        pairings.cancel(pairing_id, required_str(body, "extensionInstallId"))
        return {"ok": True}

    @app.get("/v1/pairing/{pairing_id}/events")
    async def pairing_events(pairing_id: str):
        queue = pairings.subscribe(pairing_id)

        async def stream():
            try:
                while True:
                    challenge = await queue.get()
                    yield f"event: pairing\ndata: {json.dumps(public_pairing(challenge))}\n\n"
            finally:
                pairings.unsubscribe(pairing_id, queue)

        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.post("/v1/pairing/complete")
    async def complete_pairing(body: dict[str, Any]):
        credential = pairings.complete(
            required_str(body, "pairingId"),
            required_str(body, "verificationCode"),
            required_str(body, "extensionInstallId"),
        )
        return {"extensionToken": credential["token"], "extensionInstallId": credential["extensionInstallId"]}

    @app.post("/v1/sessions")
    async def create_session(body: dict[str, Any], credential=Depends(extension_auth)):
        source = required_dict(body, "source")
        if credential["extensionInstallId"] != source.get("extensionInstallId"):
            raise BridgeError(401, "UNAUTHORIZED", "Extension token does not match session export source.")
        session = vault.create(body)
        schedule_ttl_timer(session)
        return {"session": session}

    @app.get("/v1/extension/sessions")
    async def extension_sessions(credential=Depends(extension_auth)):
        await close_expired_sessions()
        return {"sessions": vault.list_by_extension(credential["extensionInstallId"])}

    @app.delete("/v1/extension/sessions/{session_id}")
    async def extension_revoke_session(session_id: str, credential=Depends(extension_auth)):
        cancel_ttl_timer(session_id)
        await browser.close(session_id)
        session = vault.revoke_by_extension(session_id, credential["extensionInstallId"])
        return {"sessionId": session["id"], "status": session["status"]}

    @app.get("/v1/sessions")
    async def list_sessions(_=Depends(api_auth)):
        await close_expired_sessions()
        return {"sessions": vault.list()}

    @app.delete("/v1/sessions/{session_id}")
    async def revoke_session(session_id: str, _=Depends(api_auth)):
        cancel_ttl_timer(session_id)
        await browser.close(session_id)
        session = vault.revoke(session_id)
        return {"sessionId": session["id"], "status": session["status"]}

    @app.post("/v1/sessions/{session_id}/browser/open")
    async def open_browser(session_id: str, body: dict[str, Any], _=Depends(api_auth)):
        await close_expired_sessions()
        stored = vault.get_active(session_id)
        opened = await browser.open(stored, required_str(body, "url"))
        session = vault.set_browser_status(session_id, "open")
        return {"sessionId": session["id"], "browserStatus": session["browserStatus"], "currentUrl": opened["currentUrl"]}

    @app.post("/v1/sessions/{session_id}/browser/navigate")
    async def navigate_browser(session_id: str, body: dict[str, Any], _=Depends(api_auth)):
        await close_expired_sessions()
        stored = vault.get_active(session_id)
        result = await browser.navigate(stored, required_str(body, "url"))
        return {"sessionId": session_id, "currentUrl": result["currentUrl"]}

    @app.get("/v1/sessions/{session_id}/browser/page")
    async def get_page(session_id: str, _=Depends(api_auth)):
        await close_expired_sessions()
        return await browser.get_page(vault.get_active(session_id))

    @app.post("/v1/sessions/{session_id}/browser/action")
    async def browser_action(session_id: str, body: dict[str, Any], _=Depends(api_auth)):
        await close_expired_sessions()
        return await browser.action(vault.get_active(session_id), body)

    @app.get("/v1/sessions/{session_id}/browser/screenshot")
    async def browser_screenshot(session_id: str, _=Depends(api_auth)):
        await close_expired_sessions()
        return await browser.screenshot(vault.get_active(session_id))

    return app


def create_default_app() -> FastAPI:
    return create_app(load_config())
