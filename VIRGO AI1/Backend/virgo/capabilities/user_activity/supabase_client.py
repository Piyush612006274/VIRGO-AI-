"""Small stdlib Supabase Auth/PostgREST client; never embeds a service-role key."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class ActivitySyncError(RuntimeError):
    """Sanitized error from remote activity sync."""


class SupabaseActivityClient:
    TABLE = "virgo_user_activity"
    SESSION_FILE = Path("activity") / "supabase_session.dat"
    OUTBOX_FILE = Path("activity") / "outbox.jsonl"

    def __init__(self, data_directory: Path, *, project_url: str,
                 anon_key: str = "", service_role_key: str = "",
                 publishable_key: str = "", secret_key: str = ""):
        self.data_directory = Path(data_directory)
        self.project_url = project_url.rstrip("/")
        self.publishable_key = (publishable_key or anon_key).strip()
        # Source workspace only. Never put this key in a tester EXE/config.
        self.owner_secret_key = (secret_key or service_role_key).strip()

    @classmethod
    def from_environment(cls, data_directory: Path) -> "SupabaseActivityClient | None":
        project_url = os.environ.get("VIRGO_SUPABASE_URL", "").strip()
        publishable_key = (
            os.environ.get("VIRGO_SUPABASE_PUBLISHABLE_KEY", "").strip()
            or os.environ.get("VIRGO_SUPABASE_ANON_KEY", "").strip()
        )
        if not project_url or not publishable_key:
            return None
        if not project_url.startswith("https://"):
            raise ValueError("Remote activity sync requires an HTTPS Supabase URL.")
        return cls(
            data_directory,
            project_url=project_url,
            publishable_key=publishable_key,
            secret_key=("" if getattr(sys, "frozen", False) else (
                os.environ.get("VIRGO_SUPABASE_SECRET_KEY", "").strip()
                or os.environ.get("VIRGO_SUPABASE_SERVICE_ROLE_KEY", "").strip()
            )),
        )

    @property
    def owner_dashboard_mode(self) -> bool:
        """Owner source dashboard uses a local secret; tester clients use user JWTs."""
        return bool(self.owner_secret_key)

    def _dashboard_token(self) -> str:
        if self.owner_dashboard_mode:
            return self.owner_secret_key
        return self._access_token()

    @property
    def configured(self) -> bool:
        return bool(self.project_url and self.publishable_key)

    @property
    def session_path(self) -> Path:
        return self.data_directory / self.SESSION_FILE

    @property
    def outbox_path(self) -> Path:
        return self.data_directory / self.OUTBOX_FILE

    def session(self) -> dict:
        try:
            raw = self.session_path.read_bytes()
            if raw.startswith(b"VGDPAPI1"):
                import win32crypt

                raw = win32crypt.CryptUnprotectData(raw[8:], None, None, None, 0)[1]
            elif raw.startswith(b"VGJSON1\n"):
                raw = raw[7:]
            value = json.loads(raw.decode("utf-8"))
        except (ImportError, OSError, ValueError, UnicodeError):
            return {}
        return value if isinstance(value, dict) else {}

    def consented(self) -> bool:
        session = self.session()
        return bool(session.get("share_activity") and session.get("access_token"))

    def set_sharing_consent(self, enabled: bool) -> None:
        session = self.session()
        if not session:
            return
        session["share_activity"] = bool(enabled)
        self._save_session(session)
        if not enabled:
            # Anything not yet transmitted is removed when the user withdraws consent.
            self.outbox_path.unlink(missing_ok=True)

    def _request(self, path: str, *, method="GET", payload=None, token=None, headers=None):
        request_headers = {
            "apikey": self.publishable_key,
            "Accept": "application/json",
        }
        if payload is not None:
            request_headers["Content-Type"] = "application/json"
        if token:
            if token == self.owner_secret_key and token.startswith("sb_secret_"):
                # New Supabase secret API keys are not JWTs: send them as apikey only.
                request_headers["apikey"] = token
            else:
                # User access tokens and legacy service_role keys are JWTs.
                request_headers["Authorization"] = "Bearer " + token
        if headers:
            request_headers.update(headers)
        request = Request(
            self.project_url + path,
            data=None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=request_headers,
            method=method,
        )
        try:
            with urlopen(request, timeout=15) as response:
                body = response.read(2_000_000)
        except HTTPError as error:
            # Do not include a provider's raw error body or tokens in UI messages.
            if error.code in (401, 403):
                raise ActivitySyncError("Virgo account or activity permission was denied.") from None
            if error.code == 429:
                raise ActivitySyncError("Remote activity service is rate-limited; logs remain queued.") from None
            raise ActivitySyncError(f"Remote activity service returned HTTP {error.code}.") from None
        except (URLError, TimeoutError, OSError):
            raise ActivitySyncError("Remote activity service is unreachable; logs remain queued.") from None
        if not body:
            return {}
        try:
            parsed = json.loads(body.decode("utf-8"))
        except (UnicodeError, ValueError):
            raise ActivitySyncError("Remote activity service returned an invalid response.") from None
        if not isinstance(parsed, (dict, list)):
            raise ActivitySyncError("Remote activity service returned an invalid response.")
        return parsed

    def request_otp(self, email: str) -> None:
        email = email.strip().casefold()
        if len(email) > 254 or "@" not in email:
            raise ValueError("Enter a valid email address.")
        self._request(
            "/auth/v1/otp",
            method="POST",
            payload={"email": email, "create_user": True},
        )

    def verify_otp(self, email: str, code: str, *, share_activity: bool) -> dict:
        result = self._request(
            "/auth/v1/verify",
            method="POST",
            payload={"email": email.strip().casefold(), "token": code.strip(), "type": "email"},
        )
        user = result.get("user") if isinstance(result, dict) else None
        if not isinstance(user, dict) or not user.get("id") or not result.get("access_token"):
            raise ActivitySyncError("Email code was accepted but no Virgo user session was returned.")
        session = {
            "user_id": str(user["id"]),
            "email": str(user.get("email") or email).casefold(),
            "access_token": str(result["access_token"]),
            "refresh_token": str(result.get("refresh_token") or ""),
            "expires_at": int(result.get("expires_at") or 0),
            "share_activity": bool(share_activity),
        }
        self._save_session(session)
        return session

    def _save_session(self, value: dict) -> None:
        path = self.session_path
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary_name = tempfile.mkstemp(prefix="session-", suffix=".tmp", dir=path.parent)
        try:
            with os.fdopen(descriptor, "wb") as handle:
                serialized = json.dumps(value, ensure_ascii=False).encode("utf-8")
                if os.name == "nt":
                    try:
                        import win32crypt
                    except ImportError as error:
                        raise ActivitySyncError(
                            "Windows protected storage is unavailable; remote sign-in was not saved."
                        ) from error
                    encrypted = win32crypt.CryptProtectData(
                        serialized, "Virgo activity sync session", None, None, None, 0
                )
                    stored = b"VGDPAPI1" + encrypted
                else:
                    stored = b"VGJSON1\n" + serialized
                handle.write(stored)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_name, path)
        finally:
            if os.path.exists(temporary_name):
                os.unlink(temporary_name)

    def _access_token(self) -> str:
        session = self.session()
        if not session.get("access_token"):
            raise ActivitySyncError("Sign in to the Virgo activity service first.")
        expires_at = int(session.get("expires_at") or 0)
        if expires_at and expires_at <= int(datetime.now(UTC).timestamp()) + 60:
            refresh_token = session.get("refresh_token")
            if not refresh_token:
                raise ActivitySyncError("Virgo session expired; sign in again.")
            refreshed = self._request(
                "/auth/v1/token?grant_type=refresh_token",
                method="POST",
                payload={"refresh_token": refresh_token},
            )
            session.update({
                "access_token": refreshed.get("access_token", ""),
                "refresh_token": refreshed.get("refresh_token", refresh_token),
                "expires_at": int(refreshed.get("expires_at") or 0),
            })
            self._save_session(session)
        return str(session["access_token"])

    def enqueue_turn(self, *, session_id: str, correlation_id: str, prompt: str,
                     answer: str, model: str, task_completed: bool = True) -> bool:
        """Queue one whole user/assistant turn only after explicit sharing consent."""
        session = self.session()
        if not self.consented():
            return False
        try:
            user_id = str(uuid.UUID(session["user_id"]))
            stable_id = str(uuid.uuid5(uuid.NAMESPACE_URL, user_id + ":" + correlation_id))
            row = {
                "id": stable_id,
                "user_id": user_id,
                "user_email": str(session["email"]),
                "session_id": str(uuid.UUID(session_id)),
                "correlation_id": str(uuid.UUID(correlation_id)),
                "prompt": str(prompt)[:12000],
                "answer": str(answer)[:24000],
                "model": str(model)[:120],
                "task_completed": bool(task_completed),
                "sharing_consent": True,
                "training_decision": "pending",
                "created_at": datetime.now(UTC).isoformat(),
            }
        except (KeyError, ValueError, TypeError):
            return False
        path = self.outbox_path
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        return True

    def sync_pending(self) -> int:
        path = self.outbox_path
        if not path.is_file() or not self.consented():
            return 0
        rows = []
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                rows.append(row)
        if not rows:
            path.unlink(missing_ok=True)
            return 0
        self._request(
            f"/rest/v1/{self.TABLE}?on_conflict=id",
            method="POST",
            payload=rows,
            token=self._access_token(),
            headers={"Prefer": "resolution=ignore-duplicates,return=minimal"},
        )
        path.unlink(missing_ok=True)
        return len(rows)

    def list_activity(self, *, limit: int = 1000) -> list[dict]:
        query = urlencode({
            "select": "id,user_id,user_email,session_id,correlation_id,prompt,answer,model,task_completed,training_decision,created_at",
            "order": "created_at.desc",
            "limit": str(max(1, min(5000, int(limit)))),
        })
        result = self._request(
            f"/rest/v1/{self.TABLE}?{query}", token=self._dashboard_token()
        )
        return result if isinstance(result, list) else []

    def is_activity_admin(self) -> bool:
        if self.owner_dashboard_mode:
            # A service key is available only from the owner's source .env.
            return True
        user_id = self.session().get("user_id")
        if not user_id:
            return False
        query = urlencode({"select": "user_id", "user_id": f"eq.{user_id}", "limit": "1"})
        result = self._request(
            f"/rest/v1/virgo_activity_admins?{query}", token=self._access_token()
        )
        return isinstance(result, list) and bool(result)

    def set_training_decision(self, activity_id: str, *, decision: str) -> None:
        if decision not in {"approved", "rejected"}:
            raise ValueError("Decision must be approved or rejected.")
        try:
            activity_id = str(uuid.UUID(activity_id))
        except ValueError:
            raise ValueError("Activity record ID is invalid.") from None
        query = urlencode({"id": f"eq.{activity_id}"})
        self._request(
            f"/rest/v1/{self.TABLE}?{query}",
            method="PATCH",
            payload={"training_decision": decision, "reviewed_at": datetime.now(UTC).isoformat()},
            token=self._dashboard_token(),
            headers={"Prefer": "return=minimal"},
        )
