"""Test xác thực JWT (SPEC Giai đoạn 2): /auth/register, /auth/login, /auth/me."""
import uuid
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from sqlalchemy import func, select

from app.core.config import settings
from app.core.security import create_access_token, decode_access_token, verify_password
from app.models.enums import UserRole
from app.models.user import User
from tests.helpers import auth_header, user_payload

REGISTER = "/api/v1/auth/register"
LOGIN = "/api/v1/auth/login"
ME = "/api/v1/auth/me"


def forged_token(secret=None, **claims):
    payload = {"sub": str(uuid.uuid4()), "role": "user",
               "exp": datetime.now(timezone.utc) + timedelta(minutes=5)}
    payload.update(claims)
    payload = {k: v for k, v in payload.items() if v is not None}
    return jwt.encode(payload, secret or settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


class TestRegister:
    async def test_success_returns_201_token_and_user(self, client):
        r = await client.post(REGISTER, json=user_payload())
        assert r.status_code == 201
        body = r.json()
        assert body["token_type"] == "bearer"
        assert body["access_token"]
        user = body["user"]
        uuid.UUID(user["id"])
        assert user["email"] == "nguoidung@example.com"
        assert user["full_name"] == "Nguyễn Thị Hoa"
        assert user["role"] == "user" and user["is_active"] is True

    async def test_response_never_contains_password(self, client):
        r = await client.post(REGISTER, json=user_payload())
        assert "password" not in r.json()["user"]
        assert "matkhau123" not in r.text

    async def test_password_is_stored_hashed(self, client, db_session):
        await client.post(REGISTER, json=user_payload())
        user = (await db_session.execute(select(User))).scalar_one()
        assert user.password != "matkhau123" and user.password.startswith("pbkdf2_sha256$")
        assert verify_password("matkhau123", user.password)

    async def test_token_contains_user_id_and_role(self, client):
        body = (await client.post(REGISTER, json=user_payload())).json()
        payload = decode_access_token(body["access_token"])
        assert payload["sub"] == body["user"]["id"] and payload["role"] == "user"

    async def test_token_from_register_works_immediately(self, client):
        token = (await client.post(REGISTER, json=user_payload())).json()["access_token"]
        r = await client.get(ME, headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 200 and r.json()["email"] == "nguoidung@example.com"

    async def test_duplicate_email_returns_409_and_creates_nothing(self, client, db_session):
        assert (await client.post(REGISTER, json=user_payload())).status_code == 201
        r = await client.post(REGISTER, json=user_payload(full_name="Người Khác"))
        assert r.status_code == 409
        assert (await db_session.execute(select(func.count()).select_from(User))).scalar_one() == 1

    async def test_different_emails_can_register(self, client):
        assert (await client.post(REGISTER, json=user_payload(email="a@example.com"))).status_code == 201
        assert (await client.post(REGISTER, json=user_payload(email="b@example.com"))).status_code == 201

    @pytest.mark.parametrize("role", ["vet_officer", "farm_owner"])
    async def test_role_in_payload_is_stored(self, client, role):
        r = await client.post(REGISTER, json=user_payload(role=role))
        assert r.json()["user"]["role"] == role

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"_drop": ("email",)}, {"_drop": ("password",)}, {"_drop": ("full_name",)},
            {"email": "không-phải-email"}, {"email": ""},
            {"password": "ngan"}, {"password": "a" * 129},
            {"full_name": "A"},
            {"role": "farmer"}, {"username": "abc"},
        ],
        ids=["thiếu email", "thiếu password", "thiếu full_name", "email sai", "email rỗng",
             "password < 8", "password > 128", "tên 1 ký tự", "role sai", "trường lạ"],
    )
    async def test_invalid_payload_returns_422(self, client, db_session, kwargs):
        assert (await client.post(REGISTER, json=user_payload(**kwargs))).status_code == 422
        assert (await db_session.execute(select(func.count()).select_from(User))).scalar_one() == 0


class TestLogin:
    async def test_success(self, client, make_user):
        user = await make_user("a@example.com", password="matkhau123", role=UserRole.VET_OFFICER)
        r = await client.post(LOGIN, json={"email": "a@example.com", "password": "matkhau123"})
        assert r.status_code == 200
        body = r.json()
        assert body["token_type"] == "bearer"
        assert body["user"]["id"] == str(user.id) and body["user"]["role"] == "vet_officer"
        payload = decode_access_token(body["access_token"])
        assert payload["sub"] == str(user.id) and payload["role"] == "vet_officer"

    async def test_login_sets_last_login_at(self, client, make_user, session_factory):
        user = await make_user("a@example.com", password="matkhau123")
        assert user.last_login_at is None
        before = datetime.now(timezone.utc) - timedelta(seconds=5)
        await client.post(LOGIN, json={"email": "a@example.com", "password": "matkhau123"})
        async with session_factory() as s:
            stored = await s.get(User, user.id)
        assert stored.last_login_at is not None and stored.last_login_at >= before

    async def test_wrong_password_returns_401_and_no_last_login(self, client, make_user, session_factory):
        user = await make_user("a@example.com", password="matkhau123")
        r = await client.post(LOGIN, json={"email": "a@example.com", "password": "sai-mat-khau"})
        assert r.status_code == 401
        async with session_factory() as s:
            assert (await s.get(User, user.id)).last_login_at is None

    async def test_unknown_email_returns_401(self, client):
        r = await client.post(LOGIN, json={"email": "khong-ton-tai@example.com", "password": "matkhau123"})
        assert r.status_code == 401

    async def test_same_error_for_unknown_email_and_wrong_password(self, client, make_user):
        await make_user("a@example.com", password="matkhau123")
        wrong_pw = await client.post(LOGIN, json={"email": "a@example.com", "password": "sai-mat-khau"})
        no_user = await client.post(LOGIN, json={"email": "b@example.com", "password": "sai-mat-khau"})
        assert wrong_pw.json() == no_user.json()  # không lộ email nào đã đăng ký

    async def test_inactive_account_with_correct_password_returns_403(self, client, make_user):
        await make_user("off@example.com", password="matkhau123", is_active=False)
        r = await client.post(LOGIN, json={"email": "off@example.com", "password": "matkhau123"})
        assert r.status_code == 403

    async def test_inactive_account_with_wrong_password_returns_401(self, client, make_user):
        await make_user("off@example.com", password="matkhau123", is_active=False)
        r = await client.post(LOGIN, json={"email": "off@example.com", "password": "sai-mat-khau"})
        assert r.status_code == 401

    async def test_non_email_string_is_just_unauthorized(self, client):
        assert (await client.post(LOGIN, json={"email": "abc", "password": "x"})).status_code == 401

    @pytest.mark.parametrize("body", [{}, {"email": "a@example.com"}, {"password": "x"}])
    async def test_missing_fields_return_422(self, client, body):
        assert (await client.post(LOGIN, json=body)).status_code == 422

    async def test_register_then_login_roundtrip(self, client):
        await client.post(REGISTER, json=user_payload())
        r = await client.post(LOGIN, json={"email": "nguoidung@example.com", "password": "matkhau123"})
        assert r.status_code == 200


class TestMe:
    async def test_returns_current_user(self, client, make_user):
        user = await make_user("a@example.com", full_name="Trần Văn B", role=UserRole.ADMIN)
        r = await client.get(ME, headers=auth_header(user.id, "admin"))
        assert r.status_code == 200
        assert r.json() == {"id": str(user.id), "email": "a@example.com", "full_name": "Trần Văn B",
                            "role": "admin", "is_active": True}

    async def test_no_token_returns_401(self, client):
        r = await client.get(ME)
        assert r.status_code == 401

    @pytest.mark.parametrize("header", [
        "Bearer", "Bearer abc.def.ghi", "Basic dXNlcjpwYXNz", "Token xyz", "xyz",
    ])
    async def test_malformed_authorization_header_returns_401(self, client, header):
        assert (await client.get(ME, headers={"Authorization": header})).status_code == 401

    async def test_expired_token_returns_401(self, client, make_user):
        user = await make_user()
        token = create_access_token(str(user.id), "user", expires_minutes=-1)
        assert (await client.get(ME, headers={"Authorization": f"Bearer {token}"})).status_code == 401

    async def test_token_signed_with_other_secret_returns_401(self, client, make_user):
        user = await make_user()
        token = forged_token(secret="x" * 48, sub=str(user.id))
        assert (await client.get(ME, headers={"Authorization": f"Bearer {token}"})).status_code == 401

    async def test_token_of_unknown_user_returns_401(self, client):
        assert (await client.get(ME, headers=auth_header(uuid.uuid4()))).status_code == 401

    @pytest.mark.parametrize("claims", [{"sub": "khong-phai-uuid"}, {"sub": None}], ids=["sub không phải uuid", "thiếu sub"])
    async def test_token_with_bad_subject_returns_401(self, client, claims):
        token = forged_token(**claims)
        assert (await client.get(ME, headers={"Authorization": f"Bearer {token}"})).status_code == 401

    async def test_token_of_deactivated_user_returns_401(self, client, make_user):
        user = await make_user(is_active=False)
        assert (await client.get(ME, headers=auth_header(user.id))).status_code == 401

    async def test_401_has_www_authenticate_header(self, client):
        r = await client.get(ME, headers={"Authorization": "Bearer abc.def.ghi"})
        assert r.headers.get("www-authenticate", "").lower() == "bearer"


class TestUpdateMe:
    async def test_update_full_name_and_persist(self, client, make_user):
        user = await make_user(full_name="Tên Cũ")
        r = await client.put(ME, json={"full_name": "Tên Mới"}, headers=auth_header(user.id))
        assert r.status_code == 200 and r.json()["full_name"] == "Tên Mới"
        assert (await client.get(ME, headers=auth_header(user.id))).json()["full_name"] == "Tên Mới"

    async def test_empty_body_changes_nothing(self, client, make_user):
        user = await make_user(full_name="Giữ Nguyên")
        r = await client.put(ME, json={}, headers=auth_header(user.id))
        assert r.status_code == 200 and r.json()["full_name"] == "Giữ Nguyên"

    @pytest.mark.parametrize("body", [{"role": "admin"}, {"email": "x@example.com"}, {"is_active": False}, {"password": "matkhau999"}],
                             ids=["role", "email", "is_active", "password"])
    async def test_cannot_change_protected_fields(self, client, make_user, body):
        user = await make_user()
        assert (await client.put(ME, json=body, headers=auth_header(user.id))).status_code == 422

    async def test_privilege_escalation_is_blocked(self, client, make_user):
        user = await make_user(role=UserRole.USER)
        await client.put(ME, json={"role": "admin"}, headers=auth_header(user.id))
        assert (await client.get(ME, headers=auth_header(user.id))).json()["role"] == "user"

    async def test_full_name_too_short_returns_422(self, client, make_user):
        user = await make_user()
        assert (await client.put(ME, json={"full_name": "A"}, headers=auth_header(user.id))).status_code == 422

    async def test_requires_authentication(self, client):
        assert (await client.put(ME, json={"full_name": "Tên Mới"})).status_code == 401

    async def test_only_updates_the_caller(self, client, make_user):
        me, other = await make_user(full_name="Tôi"), await make_user(full_name="Người Khác")
        await client.put(ME, json={"full_name": "Tôi Đã Đổi"}, headers=auth_header(me.id))
        assert (await client.get(ME, headers=auth_header(other.id))).json()["full_name"] == "Người Khác"
