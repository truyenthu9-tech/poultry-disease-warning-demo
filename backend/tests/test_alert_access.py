"""Test giới hạn quyền xem và xác nhận cảnh báo theo trang trại của người dùng."""
from tests.conftest import USER

API = "/api/v1"
OTHER = {"email": "khac@example.com", "full_name": "Người Khác", "password": "matkhau123"}


async def _register_other(client) -> tuple[dict[str, str], str]:
    """Đăng ký thêm một người dùng thường, trả về header và id."""
    r = await client.post(f"{API}/auth/register", json=OTHER)
    assert r.status_code == 201, r.text
    body = r.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]["id"]


async def _setup(client, auth_headers, farm, outbreak):
    """Trang trại A thuộc tài khoản người dùng mẫu, trang trại B chưa có chủ. Cả hai nằm trong bán kính ổ dịch."""
    r = await client.post(
        f"{API}/farms", json={**farm, "name": "Trại A", "owner_user_email": USER["email"]}, headers=auth_headers
    )
    assert r.status_code == 201, r.text
    farm_a = r.json()
    r = await client.post(
        f"{API}/farms",
        json={**farm, "name": "Trại B", "location": {"latitude": 20.745, "longitude": 105.915}},
        headers=auth_headers,
    )
    assert r.status_code == 201, r.text
    farm_b = r.json()

    r = await client.post(f"{API}/outbreaks", json=outbreak, headers=auth_headers)
    assert r.status_code == 201, r.text
    outbreak_id = r.json()["id"]

    r = await client.post(f"{API}/alerts/outbreaks/{outbreak_id}/generate", headers=auth_headers)
    assert r.status_code == 201, r.text
    by_farm = {a["farm_id"]: a for a in r.json()}
    assert set(by_farm) == {farm_a["id"], farm_b["id"]}
    return farm_a, farm_b, by_farm[farm_a["id"]], by_farm[farm_b["id"]]


async def test_owner_lists_only_alerts_of_own_farm(client, auth_headers, user_headers, farm, outbreak):
    farm_a, farm_b, alert_a, alert_b = await _setup(client, auth_headers, farm, outbreak)

    mine = (await client.get(f"{API}/alerts", headers=user_headers)).json()
    assert [a["id"] for a in mine] == [alert_a["id"]]

    everything = (await client.get(f"{API}/alerts", headers=auth_headers)).json()
    assert {a["id"] for a in everything} == {alert_a["id"], alert_b["id"]}


async def test_filtering_by_another_farm_does_not_bypass_scope(
    client, auth_headers, user_headers, farm, outbreak
):
    _, farm_b, _, _ = await _setup(client, auth_headers, farm, outbreak)
    r = await client.get(f"{API}/alerts", params={"farm_id": farm_b["id"]}, headers=user_headers)
    assert r.status_code == 200 and r.json() == []


async def test_owner_can_view_and_acknowledge_own_alert(client, auth_headers, user_headers, farm, outbreak):
    _, _, alert_a, _ = await _setup(client, auth_headers, farm, outbreak)

    r = await client.get(f"{API}/alerts/{alert_a['id']}", headers=user_headers)
    assert r.status_code == 200 and r.json()["id"] == alert_a["id"]

    r = await client.patch(f"{API}/alerts/{alert_a['id']}/acknowledge", headers=user_headers)
    assert r.status_code == 200 and r.json()["status"] == "acknowledged"


async def test_cannot_view_or_acknowledge_alert_of_another_farm(
    client, auth_headers, user_headers, farm, outbreak
):
    _, _, _, alert_b = await _setup(client, auth_headers, farm, outbreak)

    # 404 giống cảnh báo không tồn tại, không lộ việc nó có tồn tại
    assert (await client.get(f"{API}/alerts/{alert_b['id']}", headers=user_headers)).status_code == 404
    r = await client.patch(f"{API}/alerts/{alert_b['id']}/acknowledge", headers=user_headers)
    assert r.status_code == 404

    # và cảnh báo đó không bị đổi
    after = (await client.get(f"{API}/alerts/{alert_b['id']}", headers=auth_headers)).json()
    assert after["status"] == alert_b["status"] != "acknowledged"


async def test_user_without_farms_sees_nothing(client, auth_headers, normal_user, farm, outbreak):
    _, _, alert_a, _ = await _setup(client, auth_headers, farm, outbreak)
    other_headers, _ = await _register_other(client)

    assert (await client.get(f"{API}/alerts", headers=other_headers)).json() == []
    assert (await client.get(f"{API}/alerts/{alert_a['id']}", headers=other_headers)).status_code == 404
    r = await client.patch(f"{API}/alerts/{alert_a['id']}/acknowledge", headers=other_headers)
    assert r.status_code == 404


async def test_vet_officer_sees_all_alerts(client, auth_headers, normal_user, farm, outbreak):
    await _setup(client, auth_headers, farm, outbreak)
    other_headers, other_id = await _register_other(client)

    r = await client.put(f"{API}/auth/users/{other_id}/role", json={"role": "vet_officer"}, headers=auth_headers)
    assert r.status_code == 200
    assert len((await client.get(f"{API}/alerts", headers=other_headers)).json()) == 2


async def test_unlinking_owner_removes_access(client, auth_headers, user_headers, farm, outbreak):
    farm_a, _, alert_a, _ = await _setup(client, auth_headers, farm, outbreak)

    r = await client.put(f"{API}/farms/{farm_a['id']}", json={"owner_user_email": None}, headers=auth_headers)
    assert r.status_code == 200 and r.json()["owner_user_id"] is None
    assert (await client.get(f"{API}/alerts", headers=user_headers)).json() == []
    assert (await client.get(f"{API}/alerts/{alert_a['id']}", headers=user_headers)).status_code == 404


async def test_update_without_owner_field_keeps_owner(client, auth_headers, user_headers, farm, outbreak):
    farm_a, _, alert_a, _ = await _setup(client, auth_headers, farm, outbreak)
    r = await client.put(f"{API}/farms/{farm_a['id']}", json={"capacity": 123}, headers=auth_headers)
    assert r.status_code == 200
    assert (await client.get(f"{API}/alerts/{alert_a['id']}", headers=user_headers)).status_code == 200


async def test_assigning_unknown_owner_email_returns_404(client, auth_headers, farm):
    r = await client.post(
        f"{API}/farms", json={**farm, "owner_user_email": "khong-co@example.com"}, headers=auth_headers
    )
    assert r.status_code == 404
    assert (await client.get(f"{API}/farms", headers=auth_headers)).json() == []  # không lưu gì


async def test_only_staff_can_assign_owner(client, user_headers, normal_user, farm):
    r = await client.post(f"{API}/farms", json={**farm, "owner_user_email": USER["email"]}, headers=user_headers)
    assert r.status_code == 403


async def test_owner_sees_contacts_of_own_farm_only(client, auth_headers, user_headers, normal_user, farm, outbreak):
    farm_a, farm_b, _, _ = await _setup(client, auth_headers, farm, outbreak)

    own = (await client.get(f"{API}/farms/{farm_a['id']}", headers=user_headers)).json()
    assert own["phone"] == farm["phone"] and own["email"] == farm["email"]
    assert own["owner_user_id"] is None  # tài khoản sở hữu chỉ dành cho nhân viên

    other = (await client.get(f"{API}/farms/{farm_b['id']}", headers=user_headers)).json()
    assert other["phone"] is None and other["email"] is None and other["owner_name"] is None

    staff_view = (await client.get(f"{API}/farms/{farm_a['id']}", headers=auth_headers)).json()
    assert staff_view["owner_user_id"] == str(normal_user.id)


async def test_mine_filter_lists_only_own_farms(client, auth_headers, user_headers, farm, outbreak):
    farm_a, _, _, _ = await _setup(client, auth_headers, farm, outbreak)
    r = await client.get(f"{API}/farms", params={"mine": "true"}, headers=user_headers)
    assert [f["id"] for f in r.json()] == [farm_a["id"]]
    assert len((await client.get(f"{API}/farms", headers=user_headers)).json()) == 2
