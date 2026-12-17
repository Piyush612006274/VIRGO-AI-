import json
import uuid

import pytest

from virgo.capabilities.user_activity.supabase_client import (
    ActivitySyncError,
    SupabaseActivityClient,
)


def _session(client, *, consent=True):
    client._save_session({
        "user_id": str(uuid.uuid4()),
        "email": "tester@example.com",
        "access_token": "access-token-private",
        "refresh_token": "refresh-token-private",
        "expires_at": 4_000_000_000,
        "share_activity": consent,
    })


def test_session_tokens_are_not_written_as_plaintext(tmp_path):
    client = SupabaseActivityClient(
        tmp_path, project_url="https://example.supabase.co", anon_key="public-test-key"
    )
    _session(client)
    stored = client.session_path.read_bytes()
    assert b"access-token-private" not in stored
    assert b"refresh-token-private" not in stored
    assert client.session()["email"] == "tester@example.com"


def test_activity_is_never_queued_without_explicit_consent(tmp_path):
    client = SupabaseActivityClient(
        tmp_path, project_url="https://example.supabase.co", anon_key="public-test-key"
    )
    _session(client, consent=False)
    added = client.enqueue_turn(
        session_id=str(uuid.uuid4()), correlation_id=str(uuid.uuid4()),
        prompt="hello", answer="hi", model="test",
    )
    assert added is False
    assert not client.outbox_path.exists()


def test_approved_upload_queues_consent_flag_and_stable_identity(tmp_path, monkeypatch):
    client = SupabaseActivityClient(
        tmp_path, project_url="https://example.supabase.co", anon_key="public-test-key"
    )
    _session(client)
    ids = (str(uuid.uuid4()), str(uuid.uuid4()))
    assert client.enqueue_turn(
        session_id=ids[0], correlation_id=ids[1], prompt="Explain a small task",
        answer="This answer completes the requested task.", model="test",
    )
    row = json.loads(client.outbox_path.read_text(encoding="utf-8"))
    assert row["sharing_consent"] is True
    assert row["user_id"] == client.session()["user_id"]
    first_id = row["id"]
    assert client.enqueue_turn(
        session_id=ids[0], correlation_id=ids[1], prompt="Explain a small task",
        answer="This answer completes the requested task.", model="test",
    )
    rows = [json.loads(line) for line in client.outbox_path.read_text(encoding="utf-8").splitlines()]
    assert rows[0]["id"] == rows[1]["id"] == first_id

    sent = []
    monkeypatch.setattr(client, "_request", lambda *args, **kwargs: sent.append((args, kwargs)) or {})
    assert client.sync_pending() == 2
    assert not client.outbox_path.exists()
    assert sent[0][1]["headers"]["Prefer"] == "resolution=ignore-duplicates,return=minimal"


def test_withdrawing_consent_discards_unsent_activity(tmp_path):
    client = SupabaseActivityClient(
        tmp_path, project_url="https://example.supabase.co", anon_key="public-test-key"
    )
    _session(client)
    client.outbox_path.parent.mkdir(parents=True, exist_ok=True)
    client.outbox_path.write_text('{"prompt":"private"}\n', encoding="utf-8")
    client.set_sharing_consent(False)
    assert not client.consented()
    assert not client.outbox_path.exists()


def test_email_otp_login_persists_user_and_explicit_consent(tmp_path, monkeypatch):
    client = SupabaseActivityClient(
        tmp_path, project_url="https://example.supabase.co", anon_key="public-test-key"
    )
    calls = []

    def request(path, **kwargs):
        calls.append((path, kwargs))
        if path == "/auth/v1/verify":
            return {
                "user": {"id": str(uuid.uuid4()), "email": "tester@example.com"},
                "access_token": "private-access",
                "refresh_token": "private-refresh",
                "expires_at": 4_000_000_000,
            }
        return {}

    monkeypatch.setattr(client, "_request", request)
    client.request_otp(" Tester@Example.com ")
    session = client.verify_otp("tester@example.com", "123456", share_activity=True)
    assert calls[0][0] == "/auth/v1/otp"
    assert calls[0][1]["payload"]["email"] == "tester@example.com"
    assert calls[1][0] == "/auth/v1/verify"
    assert session["share_activity"] is True
    assert client.consented()


def test_expired_access_token_refreshes_before_requests(tmp_path, monkeypatch):
    client = SupabaseActivityClient(
        tmp_path, project_url="https://example.supabase.co", anon_key="public-test-key"
    )
    _session(client)
    value = client.session()
    value["expires_at"] = 1
    client._save_session(value)
    calls = []

    def request(path, **kwargs):
        calls.append(path)
        return {
            "access_token": "refreshed-access",
            "refresh_token": "refreshed-refresh",
            "expires_at": 4_000_000_000,
        }

    monkeypatch.setattr(client, "_request", request)
    assert client._access_token() == "refreshed-access"
    assert calls == ["/auth/v1/token?grant_type=refresh_token"]
    assert client.session()["refresh_token"] == "refreshed-refresh"


def test_owner_dashboard_uses_local_service_key_without_owner_login(tmp_path, monkeypatch):
    client = SupabaseActivityClient(
        tmp_path, project_url="https://example.supabase.co", publishable_key="sb_publishable_test",
        secret_key="sb_secret_owner-test",
    )
    activity_id = str(uuid.uuid4())
    calls = []

    def request(path, **kwargs):
        calls.append((path, kwargs))
        if path.startswith("/rest/v1/virgo_user_activity?") and kwargs.get("method", "GET") == "GET":
            return [{"id": activity_id, "training_decision": "pending"}]
        return {}

    monkeypatch.setattr(client, "_request", request)
    assert client.is_activity_admin()
    assert client.list_activity()[0]["id"] == activity_id
    assert calls[0][1]["token"] == "sb_secret_owner-test"
    client.set_training_decision(activity_id, decision="approved")
    assert calls[-1][1]["method"] == "PATCH"
    assert calls[-1][1]["payload"]["training_decision"] == "approved"
    assert calls[-1][1]["token"] == "sb_secret_owner-test"


def test_frozen_client_never_loads_owner_service_key(tmp_path, monkeypatch):
    monkeypatch.setenv("VIRGO_SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("VIRGO_SUPABASE_ANON_KEY", "public-test-key")
    monkeypatch.setenv("VIRGO_SUPABASE_SERVICE_ROLE_KEY", "must-not-be-in-exe")
    monkeypatch.setattr("sys.frozen", True, raising=False)

    client = SupabaseActivityClient.from_environment(tmp_path)

    assert client is not None
    assert client.owner_dashboard_mode is False
    assert client.owner_secret_key == ""


def test_new_secret_key_uses_apikey_header_without_bearer(tmp_path, monkeypatch):
    from virgo.capabilities.user_activity import supabase_client

    client = SupabaseActivityClient(
        tmp_path, project_url="https://example.supabase.co",
        publishable_key="sb_publishable_public", secret_key="sb_secret_private",
    )
    captured = []

    class Response:
        def __enter__(self): return self
        def __exit__(self, *_args): return False
        def read(self, _limit): return b"[]"

    monkeypatch.setattr(
        supabase_client, "urlopen",
        lambda request, timeout: captured.append(request) or Response(),
    )
    client._request("/rest/v1/virgo_user_activity", token=client.owner_secret_key)

    assert captured[0].get_header("Apikey") == "sb_secret_private"
    assert captured[0].get_header("Authorization") is None


def test_failed_sync_keeps_local_outbox_for_retry(tmp_path, monkeypatch):
    client = SupabaseActivityClient(
        tmp_path, project_url="https://example.supabase.co", anon_key="public-test-key"
    )
    _session(client)
    client.enqueue_turn(
        session_id=str(uuid.uuid4()), correlation_id=str(uuid.uuid4()),
        prompt="Can this retry?", answer="Yes, when the service returns.", model="test",
    )
    monkeypatch.setattr(
        client, "_request",
        lambda *args, **kwargs: (_ for _ in ()).throw(ActivitySyncError("offline")),
    )
    with pytest.raises(ActivitySyncError, match="offline"):
        client.sync_pending()
    assert client.outbox_path.is_file()
