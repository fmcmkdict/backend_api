"""Use a dedicated PostgreSQL URL for the locking and HTTP integration tests."""
import asyncio
import os
from datetime import timedelta
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.schema import CreateSchema, DropSchema

from src.api.router import api_router
from src.core.config import settings
from src.core.database import Base, get_db
from src.core.deps import get_current_user
from src.core.security import create_activation_token, utc_now, verify_activation_token, verify_password
from src.models.onboarding import AccountActivationToken, OnboardingBatch, OnboardingRecovery
from src.models.permission import Permission
from src.models.role import Role
from src.models.user import User
from src.repositories.onboarding import OnboardingRepository
from src.repositories.user import UserRepository
from src.schemas.user import UserCreate
from src.services import onboarding
from src.services.auth import AuthService
from src.tasks import email


def test_invitation_requires_exact_signature():
    invitation_id = uuid4()
    token = create_activation_token(invitation_id)
    assert verify_activation_token(token) == invitation_id
    for wrong in ("", "invalid.jwt.token", token[:-1], token[:33] + "0" * 64, "é" * 97):
        with pytest.raises(HTTPException) as error:
            verify_activation_token(wrong)
        assert error.value.status_code == 401


@pytest_asyncio.fixture
async def sessions(monkeypatch):
    url = os.getenv("ACTIVATION_TEST_URL")
    if not url:
        pytest.skip("Set ACTIVATION_TEST_URL to a test PostgreSQL URL.")
    schema = "invitation_" + uuid4().hex
    engine = create_async_engine(url, execution_options={"schema_translate_map": {None: schema}})
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.execute(CreateSchema(schema))
        await conn.run_sync(Base.metadata.create_all)
    try:
        monkeypatch.setattr(email, "asyncSessionLocal", factory)
        monkeypatch.setattr(email.send_activation_email, "kiq", AsyncMock())
        yield factory
    finally:
        async with engine.begin() as conn:
            await conn.execute(DropSchema(schema, cascade=True))
        await engine.dispose()


@pytest_asyncio.fixture
async def client(sessions):
    app = FastAPI()
    app.include_router(api_router)

    async def database():
        async with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = database
    caller = User(id=998, is_active=True, is_superuser=False, roles=[])
    app.dependency_overrides[get_current_user] = lambda: caller
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as http:
        assert (await http.get(BASE + "/activation-summary")).status_code == 403
        caller.is_superuser = True
        yield http


@pytest_asyncio.fixture
async def staff_http(sessions):
    """Use the real session dependencies for the user completing setup."""
    app = FastAPI()
    app.include_router(api_router)

    async def database():
        async with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = database
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://test"
    ) as http:
        yield http


BASE = settings.api_prefix + "/onboarding"
ACTIVATE = settings.api_prefix + "/auth/activate"
AUTH = settings.api_prefix + "/auth"
VERIFIED = {"identity_verified": True, "reason": "Verified in person, case HR-123"}


@pytest_asyncio.fixture
async def pending_account(sessions):
    async with sessions() as db:
        result = await AuthService(UserRepository(db)).register_demo_user(UserCreate(
            sur_name="Example", first_name="Staff", ippis_number="pending", email="pending@example.org"
        ))
        invitation = (await db.scalars(select(AccountActivationToken))).one()
        return BASE + f"/users/{result.user.id}", create_activation_token(invitation.id)


@pytest.mark.asyncio
async def test_one_time_handover_and_completion(client, staff_http, sessions, pending_account):
    account, link = pending_account
    issue = account + "/issue-temporary-password"
    assert (await client.post(issue, json={**VERIFIED, "identity_verified": False})).status_code == 400
    result = await client.post(issue, json=VERIFIED)
    assert result.status_code == 200 and result.headers["cache-control"] == "no-store"
    password = result.json()["temporary_password"]
    assert (await client.post(ACTIVATE, json={"token": link, "password": "NewPass123!"})).status_code == 401
    assert (await client.post(account + "/resend-activation")).status_code == 409
    detail = (await client.get(account + "/activation-status")).json()
    assert detail["activation_status"] == "PASSWORD_CHANGE_REQUIRED"
    assert password not in str(detail) and not detail["has_valid_token"]
    credentials = {"username": "pending", "password": password}
    login = await staff_http.post(AUTH + "/login", json=credentials)
    assert login.status_code == 200 and login.json()["must_change_password"]
    assert (await staff_http.post(AUTH + "/login", json=credentials)).status_code == 401
    assert (await staff_http.get(BASE + "/activation-summary")).status_code == 403
    assert (await staff_http.post(AUTH + "/refresh")).status_code == 200
    old_cookies = httpx.Cookies(staff_http.cookies)
    changed = await staff_http.post(AUTH + "/change-password", json={
        "current_password": password, "new_password": "NewPass123!",
    })
    assert changed.status_code == 200
    assert (await staff_http.get(settings.api_prefix + "/users/me")).json()["must_change_password"] is False
    staff_http.cookies = old_cookies
    assert (await staff_http.post(AUTH + "/refresh")).status_code == 401
    assert (await staff_http.get(settings.api_prefix + "/users/me")).status_code == 401
    state = (await client.get(account + "/activation-status")).json()
    assert state["activation_status"] == "SETUP_COMPLETE" and state["activated_at"]
    summary = (await client.get(BASE + "/activation-summary")).json()
    assert summary["setup_complete"] == 1 and summary["email_activation_required"] == 0
    assert (await client.post(issue, json=VERIFIED)).status_code == 409
    assert (await client.post(account + "/change-activation-email",
                              json={**VERIFIED, "email": "another@example.org"})).status_code == 409
    async with sessions() as db:
        audit = (await db.scalars(select(OnboardingRecovery))).one()
        assert audit.admin_id == 998 and audit.user_id == result.json()["user_id"]
        assert audit.reason == VERIFIED["reason"] and audit.action == "ISSUE_TEMPORARY_PASSWORD"


@pytest.mark.asyncio
async def test_replace_email_and_revoke_old_credentials(client, staff_http, sessions, pending_account):
    account, link = pending_account
    change = account + "/change-activation-email"
    data = {**VERIFIED, "email": "Replacement@example.org"}
    assert (await client.post(change, json={**VERIFIED, "email": "pending@example.org"})).status_code == 409
    result = await client.post(change, json=data)
    assert result.status_code == 200 and "token" not in result.json()
    assert (await client.post(ACTIVATE, json={"token": link, "password": "NewPass123!"})).status_code == 401
    original_replacement = email.send_activation_email.kiq.call_args.kwargs["invitation_id"]
    password = (await client.post(account + "/issue-temporary-password", json=VERIFIED)).json()["temporary_password"]
    assert (await staff_http.post(AUTH + "/login", json={"username": "pending", "password": password})).status_code == 200
    assert (await client.post(change, json={**VERIFIED, "email": "new@example.org"})).status_code == 200
    assert (await staff_http.post(AUTH + "/refresh")).status_code == 401
    replacement = email.send_activation_email.kiq.call_args.kwargs["invitation_id"]
    for key, expected in [(original_replacement, 401), (replacement, 200)]:
        response = await staff_http.post(ACTIVATE, json={
            "token": create_activation_token(UUID(key)), "password": "NewPass123!",
        })
        assert response.status_code == expected
    state = (await client.get(account + "/activation-status")).json()
    assert state["email"] == "new@example.org" and state["activation_status"] == "ACTIVATED"


@pytest.mark.asyncio
async def test_legacy_review_expiry_and_duplicate_rollback(client, sessions, pending_account, staff_http):
    account, link = pending_account
    async with sessions() as db:
        old = User(first_name="Old", sur_name="Staff", username="old", hashed_password="old",
                   email="old@example.org")
        db.add(old)
        await db.commit()
        issue = BASE + f"/users/{old.id}/issue-temporary-password"
        assert (await client.post(issue, json=VERIFIED)).status_code == 409
        response = await client.post(account + "/change-activation-email",
                                     json={**VERIFIED, "email": "Old@example.org"})
        assert response.status_code == 409
        assert (await client.get(account + "/activation-status")).json()["has_valid_token"]
        issued = await client.post(issue, json={**VERIFIED, "legacy_reviewed": True})
        assert issued.status_code == 200
        await db.refresh(old)
        old.temporary_password_expires_at = utc_now() - timedelta(seconds=1)
        await db.commit()
        response = await staff_http.post(AUTH + "/login", json={
            "username": "old", "password": issued.json()["temporary_password"]
        })
        assert response.status_code == 401
        assert (await client.get(BASE + "/activation-summary")).json()["password_expired"] == 1


@pytest.mark.asyncio
async def test_registration_resend_and_concurrent_consumption(client, sessions, monkeypatch):
    async with sessions() as db:
        result = await AuthService(UserRepository(db)).register_demo_user(UserCreate(
            sur_name="Staff", first_name="One", ippis_number="staff1", email="staff1@example.org"
        ))
        user_id = result.user.id
    assert result.activation_email_sent
    first_id = email.send_activation_email.kiq.call_args.kwargs["invitation_id"]
    delivery = AsyncMock(return_value={"success": True, "message_ids": ["test"]})
    monkeypatch.setattr(email.mailtrap_client, "send_email", delivery)
    resend = BASE + f"/users/{user_id}/resend-activation"
    response = await client.post(resend)
    assert response.status_code == 200
    assert "token" not in response.json()
    await email.send_activation_email(first_id)
    delivery.assert_not_awaited()
    second_id = email.send_activation_email.kiq.call_args.kwargs["invitation_id"]
    await email.send_activation_email(second_id)
    delivery.assert_awaited_once()
    token = delivery.call_args.kwargs["text_body"].split("?token=")[1].split()[0]
    detail = BASE + f"/users/{user_id}/activation-status"
    pending = (await client.get(detail)).json()
    assert pending["activation_sent_at"] and pending["has_valid_token"]
    outstanding = (await client.get(BASE + "/activations?has_valid_token=true")).json()
    assert outstanding["total"] == 1 and outstanding["items"][0] == pending
    assert (await client.get(BASE + "/activation-summary")).json()["valid_outstanding_tokens"] == 1

    async def activate(link):
        return await client.post(ACTIVATE, json={"token": link, "password": "Test-pass-482!"})

    assert (await activate(create_activation_token(UUID(first_id)))).status_code == 401
    responses = await asyncio.gather(activate(token), activate(token))
    assert sorted(r.status_code for r in responses) == [200, 401]
    assert (await client.post(resend)).status_code == 409
    state = (await client.get(detail)).json()
    assert state["activation_status"] == "ACTIVATED"
    assert state["activated_at"] and not state["has_valid_token"]
    assert (await client.get(BASE + "/activations?has_valid_token=true")).json()["total"] == 0
    summary = (await client.get(BASE + "/activation-summary")).json()
    assert summary["activated"] == 1 and summary["activation_rate"] == 100.0
    async with sessions() as db:
        user = await db.get(User, user_id)
        assert verify_password("Test-pass-482!", user.hashed_password)
        assert (await db.get(AccountActivationToken, UUID(second_id))).used_at == user.activated_at


@pytest.mark.asyncio
async def test_recovery_authorization_and_email_queue_retry(staff_http, sessions, pending_account):
    account, link = pending_account
    async with sessions() as db:
        admin = User(first_name="Admin", sur_name="Staff", username="hrstaff",
                     hashed_password="unused", roles=[Role(name="hr_admin", permissions=[])])
        db.add(admin)
        await db.commit()
        session = AuthService(UserRepository(db)).issue_tokens(admin)
        staff_http.cookies.set(settings.access_cookie_name, session[0])
        replace = account + "/change-activation-email"
        body = {**VERIFIED, "email": "updated@example.org"}
        assert (await staff_http.post(replace, json=body)).status_code == 403
        admin.roles[0].permissions.append(Permission(name="user:manage"))
        await db.commit()
        own = BASE + f"/users/{admin.id}/issue-temporary-password"
        assert (await staff_http.post(own, json=VERIFIED)).status_code == 403
        email.send_activation_email.kiq.side_effect = OSError("queue offline")
        assert (await staff_http.post(replace, json=body)).status_code == 503
        state = (await staff_http.get(account + "/activation-status")).json()
        assert state["email"] == body["email"] and state["activation_sent_at"] is None
        assert (await staff_http.post(ACTIVATE, json={"token": link, "password": "NewPass123!"})).status_code == 401
        email.send_activation_email.kiq.side_effect = None
        assert (await staff_http.post(account + "/resend-activation")).status_code == 200
        audit = (await db.scalars(select(OnboardingRecovery))).one()
        assert audit.action == "CHANGE_ACTIVATION_EMAIL" and audit.admin_id == admin.id


@pytest.mark.asyncio
async def test_competing_temporary_logins_and_reissue(client, staff_http, pending_account):
    account, _ = pending_account
    issue = account + "/issue-temporary-password"
    first = (await client.post(issue, json=VERIFIED)).json()
    credentials = {"username": "pending", "password": first["temporary_password"]}
    responses = await asyncio.gather(
        staff_http.post(AUTH + "/login", json=credentials),
        staff_http.post(AUTH + "/login", json=credentials),
    )
    assert sorted(r.status_code for r in responses) == [200, 401]
    second = (await client.post(issue, json=VERIFIED)).json()
    assert (await staff_http.post(AUTH + "/refresh")).status_code == 401
    assert (await staff_http.post(AUTH + "/login", json=credentials)).status_code == 401
    credentials["password"] = second["temporary_password"]
    assert (await staff_http.post(AUTH + "/login", json=credentials)).status_code == 200


@pytest.mark.asyncio
async def test_bulk_expiry_and_legacy_counts(client, sessions, monkeypatch):
    records = (b"sur_name,first_name,ippis_number,email\n"
               b"Test,Bulk,12345,bulk1@example.org\n"
               b"Test,Temp,12346,\n")
    monkeypatch.setattr(onboarding, "fetch_file_content", AsyncMock(return_value=records))
    monkeypatch.setattr(onboarding, "upload_raw_file", AsyncMock(return_value={}))
    async with sessions() as db:
        legacy = User(first_name="Old", sur_name="Staff", username="old", hashed_password="old",
                      email="legacy@example.org")
        batch = OnboardingBatch(original_filename="staff.csv", cloudinary_public_id="test")
        db.add_all([legacy, batch])
        await db.commit()
        batch_id = batch.id
        await onboarding.OnboardingService(OnboardingRepository(db), db).process_batch(batch_id, "test")
        invitation = (await db.scalars(select(AccountActivationToken))).one()
        invitation.expires_at = utc_now() - timedelta(seconds=1)
        await db.commit()
        token = create_activation_token(invitation.id)
        legacy_id = legacy.id
    summary = (await client.get(BASE + "/activation-summary")).json()
    assert summary["unknown"] == 1 and summary["total_accounts"] == 3
    assert (await client.post(BASE + f"/users/{legacy_id}/resend-activation")).status_code == 409
    batch_summary = (await client.get(BASE + f"/batches/{batch_id}/activation-summary")).json()
    assert batch_summary["total_accounts"] == 2 and batch_summary["not_required"] == 1
    assert batch_summary["expired"] == 1 and batch_summary["valid_outstanding_tokens"] == 0
    page = (await client.get(BASE + f"/activations?status=EXPIRED&batch_id={batch_id}&search=BuLk")).json()
    assert page["total"] == 1 and page["items"][0]["username"] == "12345"
    filtered = await client.get(BASE + "/activations", params={
        "search": "legacy", "batch_id": batch_id, "has_valid_token": False,
    })
    assert filtered.json() == {"total": 0, "items": []}
    assert (await client.post(ACTIVATE, json={"token": token, "password": "NewPass123!"})).status_code == 401
    assert (await client.get(BASE + "/batches/999/activation-summary")).status_code == 404


@pytest.mark.asyncio
async def test_activation_search_fields_and_pagination(client, sessions):
    async with sessions() as db:
        db.add_all([
            User(first_name="Alice", sur_name="Nelson", other_name="Helen", username="a_jones",
                 email="alias@example.org", ippis_number="12345", file_number="HR-50%",
                 hashed_password="unused"),
            User(first_name="Alina", sur_name="Brown", username="aXjones", hashed_password="unused"),
            User(first_name="Ann", sur_name="Smith", username="other", hashed_password="unused"),
        ])
        await db.commit()

    async def search(term, **filters):
        response = await client.get(BASE + "/activations", params={"search": term, **filters})
        assert response.status_code == 200
        return response.json()

    for term in (" NeLsOn ", "LIC", "hele", "a_j", "ALIAS@", "234", "HR-", "%"):
        page = await search(term)
        assert page["total"] == 1 and page["items"][0]["username"] == "a_jones"
    page = await search("Ali", skip=1, limit=1)
    assert page["total"] == 2 and page["items"][0]["username"] == "aXjones"
    assert (await search("  "))["total"] == 3
    assert await search("missing") == {"total": 0, "items": []}
    assert (await client.get(BASE + "/activations", params={"search": "a" * 101})).status_code == 422


@pytest.mark.asyncio
async def test_blocked_recipient_changed_email_and_queue_failure(client, sessions):
    async with sessions() as db:
        result = await AuthService(UserRepository(db)).register_demo_user(UserCreate(
            sur_name="Staff", first_name="Two", ippis_number="staff2", email="staff2@example.org"
        ))
        user = result.user
        user.is_active = False
        await db.commit()
        invitation = (await db.scalars(select(AccountActivationToken))).one()
        payload = {"token": create_activation_token(invitation.id), "password": "NewPass123!"}
        resend = BASE + f"/users/{user.id}/resend-activation"
        assert (await client.post(ACTIVATE, json=payload)).status_code == 403
        assert (await client.post(resend)).status_code == 409
        user.is_active = True
        user.email = "changed@example.org"
        await db.commit()
        assert (await client.post(ACTIVATE, json=payload)).status_code == 401
        email.send_activation_email.kiq.side_effect = OSError("queue unavailable")
        assert (await client.post(resend)).status_code == 503
        email.send_activation_email.kiq.side_effect = None
        assert (await client.post(resend)).status_code == 200
        assert (await client.post(ACTIVATE, json=payload)).status_code == 401
        summary = (await client.get(BASE + "/activation-summary")).json()
        assert summary["pending"] == summary["valid_outstanding_tokens"] == 1
