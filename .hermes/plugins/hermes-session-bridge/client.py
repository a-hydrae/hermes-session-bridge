"""Small stdlib Bridge API client for the Hermes plugin."""

from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any


DEFAULT_API_URL = "http://127.0.0.1:8080"
SECRET_KEY_RE = re.compile(
    r"(^|[-_])(value|cookie|cookies|authorization|set-cookie|csrf|token|secret|password)([-_]|$)",
    re.IGNORECASE,
)


def load_config(args: dict | None = None) -> dict[str, Any]:
    args = args or {}
    env_file = load_hermes_env_file()
    env_candidates = hermes_env_candidates()
    api_url, api_url_source = first_config_value(
        ("argument", args.get("bridge_api_url")),
        ("environment", os.getenv("HERMES_SESSION_BRIDGE_API_URL")),
        ("environment", os.getenv("BRIDGE_API_URL")),
        ("hermes_env_file", env_file.get("HERMES_SESSION_BRIDGE_API_URL")),
        ("hermes_env_file", env_file.get("BRIDGE_API_URL")),
        ("default", DEFAULT_API_URL),
    )
    token, token_source = first_config_value(
        ("argument", args.get("bridge_api_token")),
        ("environment", os.getenv("HERMES_SESSION_BRIDGE_API_TOKEN")),
        ("environment", os.getenv("BRIDGE_API_TOKEN")),
        ("hermes_env_file", env_file.get("HERMES_SESSION_BRIDGE_API_TOKEN")),
        ("hermes_env_file", env_file.get("BRIDGE_API_TOKEN")),
        ("missing", ""),
    )
    admin_token, admin_token_source = first_config_value(
        ("argument", args.get("bridge_admin_token")),
        ("environment", os.getenv("HERMES_SESSION_BRIDGE_ADMIN_TOKEN")),
        ("environment", os.getenv("BRIDGE_ADMIN_TOKEN")),
        ("hermes_env_file", env_file.get("HERMES_SESSION_BRIDGE_ADMIN_TOKEN")),
        ("hermes_env_file", env_file.get("BRIDGE_ADMIN_TOKEN")),
        ("missing", ""),
    )
    timeout_seconds = args.get("timeout_seconds") or os.getenv("HERMES_SESSION_BRIDGE_TIMEOUT_SECONDS") or 30
    return {
        "api_url": str(api_url).rstrip("/") + "/",
        "token": str(token),
        "admin_token": str(admin_token),
        "api_url_source": api_url_source,
        "token_source": token_source,
        "admin_token_source": admin_token_source,
        "env_candidates": [str(candidate) for candidate in env_candidates],
        "env_candidates_existing": [str(candidate) for candidate in env_candidates if candidate.exists()],
        "timeout_seconds": float(timeout_seconds),
    }


def first_config_value(*candidates: tuple[str, Any]) -> tuple[Any, str]:
    for source, value in candidates:
        if value:
            return value, source
    return "", "missing"


def load_hermes_env_file() -> dict[str, str]:
    values: dict[str, str] = {}

    for env_path in hermes_env_candidates():
        if not env_path.exists():
            continue

        try:
            lines = env_path.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            lines = env_path.read_text(encoding="latin-1").splitlines()
        except OSError:
            continue

        for line in lines:
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, value = stripped.split("=", 1)
            values.setdefault(key.strip(), unquote_env_value(value.strip()))

    return values


def load_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}

    if not path.exists():
        return values

    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except UnicodeDecodeError:
        lines = path.read_text(encoding="latin-1").splitlines()

    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        values[key.strip()] = unquote_env_value(value.strip())

    return values


def hermes_env_candidates() -> list[Path]:
    candidates = [
        Path(os.getenv("HERMES_HOME", "")) / ".env" if os.getenv("HERMES_HOME") else None,
        Path.home() / ".hermes" / ".env",
    ]

    try:
        # Bundled plugin path: ~/.hermes/hermes-agent/plugins/hermes-session-bridge/client.py
        candidates.append(Path(__file__).resolve().parents[3] / ".env")
    except IndexError:
        pass

    output: list[Path] = []
    for candidate in candidates:
        if candidate and candidate not in output:
            output.append(candidate)
    return output


def unquote_env_value(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def generate_secret() -> str:
    return secrets.token_urlsafe(32)


def default_writable_hermes_env_path() -> Path:
    home_env = Path.home() / ".hermes" / ".env"
    hermes_home = os.getenv("HERMES_HOME")
    if hermes_home:
        return Path(hermes_home) / ".env"
    return home_env


def default_bridge_project_path() -> Path:
    configured = os.getenv("HERMES_SESSION_BRIDGE_PROJECT_DIR") or os.getenv("BRIDGE_PROJECT_DIR")
    if configured:
        return Path(configured).expanduser()

    try:
        # Bundled repo path: <repo>/.hermes/plugins/hermes-session-bridge/client.py
        candidate = Path(__file__).resolve().parents[3]
        if (candidate / "docker-compose.yml").exists():
            return candidate
    except IndexError:
        pass

    return Path.cwd()


def upsert_env_values(path: Path, values: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = ""
    if path.exists():
        existing = path.read_text(encoding="utf-8")

    lines = existing.splitlines()
    seen: set[str] = set()
    output: list[str] = []

    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            output.append(line)
            continue
        key = stripped.split("=", 1)[0].strip()
        if key in values:
            output.append(f'{key}="{values[key]}"')
            seen.add(key)
        else:
            output.append(line)

    for key, value in values.items():
        if key not in seen:
            output.append(f'{key}="{value}"')

    path.write_text("\n".join(output) + "\n", encoding="utf-8")


def run_bridge_compose(project_path: Path, build: bool = True) -> dict[str, Any]:
    command = ["docker", "compose", "up"]
    if build:
        command.append("--build")
    command.extend(["bridge-api", "-d"])

    result = subprocess.run(
        command,
        cwd=project_path,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=180,
        check=False,
    )

    return {
        "command": " ".join(command),
        "cwd": str(project_path),
        "returncode": result.returncode,
        "stdout": result.stdout[-4000:],
        "stderr": result.stderr[-4000:],
    }


class BridgeApiError(Exception):
    def __init__(self, message: str, status: int | None = None, payload: Any = None) -> None:
        super().__init__(message)
        self.status = status
        self.payload = payload


class BridgeClient:
    def __init__(self, config: dict[str, Any]) -> None:
        self.api_url = config["api_url"]
        self.token = config["token"]
        self.admin_token = config["admin_token"]
        self.timeout_seconds = config["timeout_seconds"]

    def health(self) -> Any:
        return self.request("GET", "/healthz", auth=False)

    def admin_status(self) -> Any:
        return self.request("GET", "/admin/api/status", auth="admin")

    def list_pairings(self) -> Any:
        return self.request("GET", "/admin/api/pairing", auth="admin")

    def approve_pairing(self, pairing_id: str) -> Any:
        return self.request("POST", f"/admin/api/pairing/{quote_path(pairing_id)}/approve", auth="admin")

    def deny_pairing(self, pairing_id: str) -> Any:
        return self.request("POST", f"/admin/api/pairing/{quote_path(pairing_id)}/deny", auth="admin")

    def remove_pairing(self, pairing_id: str) -> Any:
        return self.request("DELETE", f"/admin/api/pairing/{quote_path(pairing_id)}", auth="admin")

    def list_sessions(self) -> Any:
        return self.request("GET", "/v1/sessions")

    def open_session(self, session_id: str, url: str) -> Any:
        return self.request(
            "POST",
            f"/v1/sessions/{quote_path(session_id)}/browser/open",
            {"url": url, "headless": True},
        )

    def navigate(self, session_id: str, url: str) -> Any:
        return self.request(
            "POST",
            f"/v1/sessions/{quote_path(session_id)}/browser/navigate",
            {"url": url},
        )

    def get_page(self, session_id: str) -> Any:
        return self.request("GET", f"/v1/sessions/{quote_path(session_id)}/browser/page")

    def action(self, session_id: str, body: dict[str, Any]) -> Any:
        return self.request("POST", f"/v1/sessions/{quote_path(session_id)}/browser/action", body)

    def screenshot(self, session_id: str) -> Any:
        return self.request("GET", f"/v1/sessions/{quote_path(session_id)}/browser/screenshot")

    def revoke_session(self, session_id: str) -> Any:
        return self.request("DELETE", f"/v1/sessions/{quote_path(session_id)}")

    def remove_session(self, session_id: str) -> Any:
        return self.request("DELETE", f"/admin/api/sessions/{quote_path(session_id)}/remove", auth="admin")

    def rotate_admin_token(self) -> Any:
        return self.request("POST", "/admin/api/token/rotate", auth="admin")

    def request(self, method: str, path: str, body: dict[str, Any] | None = None, auth: bool | str = True) -> Any:
        url = urllib.parse.urljoin(self.api_url, path.lstrip("/"))
        payload = None if body is None else json.dumps(body).encode("utf-8")
        headers = {"accept": "application/json"}
        if payload is not None:
            headers["content-type"] = "application/json"
        token = self.token if auth is True else self.admin_token if auth == "admin" else ""
        if token:
            headers["authorization"] = f"Bearer {token}"

        request = urllib.request.Request(url, data=payload, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                text = response.read().decode("utf-8")
                return parse_response(text)
        except urllib.error.HTTPError as exc:
            text = exc.read().decode("utf-8", errors="replace")
            parsed = parse_response(text)
            raise BridgeApiError(
                f"Bridge API returned HTTP {exc.code}",
                status=exc.code,
                payload=redact_secrets(parsed),
            ) from exc
        except urllib.error.URLError as exc:
            raise BridgeApiError(f"Bridge API request failed: {exc.reason}") from exc


def parse_response(text: str) -> Any:
    if not text:
        return {}
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {"raw": text}


def quote_path(value: str) -> str:
    return urllib.parse.quote(str(value), safe="")


def redact_secrets(value: Any) -> Any:
    if isinstance(value, list):
        return [redact_secrets(item) for item in value]
    if isinstance(value, dict):
        return {
            key: "[REDACTED]" if SECRET_KEY_RE.search(str(key)) else redact_secrets(entry)
            for key, entry in value.items()
        }
    return value
