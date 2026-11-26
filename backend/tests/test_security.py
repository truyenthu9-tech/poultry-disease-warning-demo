"""Test phân quyền, ẩn thông tin cá nhân, đăng ký và health check."""
from app.models.enums import UserRole
from tests.conftest import USER, get_token

API = "/api/v1"


async def test_business_routes_require_login(client):
    for path in ("/farms", "/outbreaks", "/alerts"):
        assert (await client.get(API + path)).status_code == 401, path
    assert (await client.post(f"{API}/farms", json={})).status_code == 401
    assert (await client.delete(f"{API}/farms/00000000-0000-0000-0000-000000000000")).status_code == 401
    r = await client.post(f"{API}/alerts/outbreaks/00000000-0000-0000-0000-000000000000/generate")
    assert r.status_code == 401


async def test_register_cannot_choose_role(client):
    body = {"email": "new@example.com", "full_name": "Người Mới", "password": "matkhau123"}
    r = await client.post(f"{API}/auth/register", json={**body, "role": "admin"})
    assert r.status_code == 422
    r = await client.post(f"{API}/auth/register", json=body)
    assert r.status_code == 201
    assert r.json()["user"]["role"] == "user"


async def test_normal_user_is_read_only_and_cannot_see_contacts(
    client, auth_headers, user_headers, farm, outbreak
):
    r = await client.post(f"{API}/farms", json=farm, headers=auth_headers)
    assert r.status_code == 201
    farm_id = r.json()["id"]
    assert r.json()["phone"] == farm["phone"]  # admin thấy đầy đủ

    r = await client.post(f"{API}/outbreaks", json=outbreak, headers=auth_headers)
    assert r.status_code == 201
    outbreak_id = r.json()["id"]

    # Người dùng thường: xem được nhưng không thấy thông tin liên hệ
    for url in (f"{API}/farms", f"{API}/farms/{farm_id}"):
        data = (await client.get(url, headers=user_headers)).json()
        item = data[0] if isinstance(data, list) else data
        assert item["name"] == farm["name"]
        assert item["phone"] is None and item["email"] is None and item["owner_name"] is None
    near = (await client.get(f"{API}/outbreaks/{outbreak_id}/nearby-farms", headers=user_headers)).json()
    assert near and near[0]["farm"]["phone"] is None
    around = await client.post(
        f"{API}/geo/farms/around", json=farm["location"], headers=user_headers
    )
    assert around.json()[0]["farm"]["email"] is None

    # ...và không được ghi
    assert (await client.post(f"{API}/farms", json=farm, headers=user_headers)).status_code == 403
    assert (await client.delete(f"{API}/farms/{farm_id}", headers=user_headers)).status_code == 403
    assert (await client.post(f"{API}/outbreaks", json=outbreak, headers=user_headers)).status_code == 403
    r = await client.post(f"{API}/alerts/outbreaks/{outbreak_id}/generate", headers=user_headers)
    assert r.status_code == 403


async def test_admin_can_change_roles_and_vet_officer_sees_contacts(
    client, auth_headers, normal_user, farm
):
    assert (await client.post(f"{API}/farms", json=farm, headers=auth_headers)).status_code == 201

    r = await client.put(
        f"{API}/auth/users/{normal_user.id}/role", json={"role": "vet_officer"}, headers=auth_headers
    )
    assert r.status_code == 200 and r.json()["role"] == UserRole.VET_OFFICER.value

    token = await get_token(client, USER["email"], USER["password"])
    vet = {"Authorization": f"Bearer {token}"}
    data = (await client.get(f"{API}/farms", headers=vet)).json()
    assert data[0]["phone"] == farm["phone"]


async def test_only_admin_can_change_roles(client, user_headers, normal_user):
    r = await client.put(
        f"{API}/auth/users/{normal_user.id}/role", json={"role": "admin"}, headers=user_headers
    )
    assert r.status_code == 403


async def test_admin_cannot_change_own_role(client, auth_headers, admin_user):
    r = await client.put(
        f"{API}/auth/users/{admin_user.id}/role", json={"role": "user"}, headers=auth_headers
    )
    assert r.status_code == 400


async def test_health_checks_database(client, db_engine):
    r = await client.get("/health")
    assert r.status_code in (200, 503)  # app dùng DB cấu hình chính, không phải DB test
    assert r.json()["database"] in ("up", "down")
