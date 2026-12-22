"""Regressions: one test per fixed bug (each fails without its fix)."""

from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest


def _product(client, name):
    return next(p for p in client.get("/api/products").json() if p["name"] == name)


def _buy(client, username, *lines):
    response = client.post(
        "/api/orders",
        json={"customer_username": username, "items": [{"product_id": p["id"], "quantity": q} for p, q in lines]},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_parallel_wrong_pins_are_all_counted(client):
    """Guesses sent at the same time must not share one attempt."""
    _buy(client, "pin_racer", (_product(client, "Bottled Water"), 1))
    client.post("/api/customers/pin_racer/pin", json={"pin": "2468"})

    def guess(n):
        return client.get("/api/customers/pin_racer", headers={"X-Customer-PIN": f"{n:04d}"}).status_code

    with ThreadPoolExecutor(12) as pool:
        codes = list(pool.map(guess, range(12)))
    assert codes.count(403) == 5 and codes.count(429) == 7


def test_cancelled_orders_do_not_count_as_spending(client, admin_headers):
    water, cola = _product(client, "Bottled Water"), _product(client, "Cola")
    kept = _buy(client, "canceller", (water, 1))
    dropped = _buy(client, "canceller", (cola, 3))
    response = client.patch(f"/api/orders/{dropped['id']}/status?new_status=cancelled", headers=admin_headers)
    assert response.status_code == 200
    stats = client.get("/api/customers/canceller").json()["stats"]
    assert (stats["orders"], stats["pending_orders"], stats["cancelled_orders"]) == (2, 1, 1)
    assert stats["total_spent"] == stats["avg_order"] == pytest.approx(kept["total"])
    assert (stats["items_bought"], stats["top_item"]) == (1, "Bottled Water")
    assert [(m["orders"], m["spent"]) for m in stats["orders_per_month"]] == [(1, kept["total"])]


def test_order_lines_keep_the_requested_order(client):
    water, cola = _product(client, "Bottled Water"), _product(client, "Cola")
    assert water["id"] < cola["id"]
    order = _buy(client, "line_order", (cola, 1), (water, 2))
    items = client.get("/api/customers/line_order").json()["orders"][0]["items"]
    assert [(i["product_name"], i["quantity"]) for i in items] == [("Cola", 1), ("Bottled Water", 2)]
    assert order["total"] == pytest.approx(cola["price"] + 2 * water["price"])


def test_category_and_product_updates_are_validated(client, admin_headers):
    first = client.post("/api/categories", json={"name": "Rename A"}, headers=admin_headers).json()
    client.post("/api/categories", json={"name": "Rename B"}, headers=admin_headers)
    url = f"/api/categories/{first['id']}"
    response = client.put(url, json={"name": "Rename B"}, headers=admin_headers)
    assert response.status_code == 400 and "already exists" in response.json()["detail"]
    assert client.put(url, json={"name": "Rename A", "sort_order": 3}, headers=admin_headers).status_code == 200
    product = f"/api/products/{_product(client, 'Cola')['id']}"
    for field in ("name", "price", "is_active"):
        assert client.put(product, json={field: None}, headers=admin_headers).status_code == 422


def test_admin_cannot_deactivate_themselves(client, admin_headers):
    me = client.get("/api/auth/me", headers=admin_headers).json()
    assert client.put(f"/api/users/{me['id']}", json={"is_active": False}, headers=admin_headers).status_code == 400
    assert client.get("/api/auth/me", headers=admin_headers).status_code == 200


def test_new_product_does_not_inherit_a_deleted_ones_history(client, admin_headers):
    def create(name):
        body = {"name": name, "price": 1, "stock": 1}
        return client.post("/api/products", json=body, headers=admin_headers).json()["id"]

    old = create("Short-lived")
    client.post(f"/api/products/{old}/restock", json={"quantity": 5}, headers=admin_headers)
    assert client.delete(f"/api/products/{old}", headers=admin_headers).status_code == 204
    new = create("Successor")
    assert client.get(f"/api/products/{new}/restocks", headers=admin_headers).json() == []
    client.delete(f"/api/products/{new}", headers=admin_headers)


def test_report_ranges_are_bounded(client, admin_headers):
    assert client.get("/api/reports/sales-by-day?days=99999999999", headers=admin_headers).status_code == 422
    assert client.get("/api/reports/top-products?limit=0", headers=admin_headers).status_code == 422


def test_auth_outage_does_not_sign_admins_out(client, stack, admin_headers):
    """A 401 makes the browser drop the session; an outage must answer 502 instead."""

    def down(request):
        raise httpx.ConnectError("connection refused", request=request)

    auth_client = stack.apps["catalog"].state.clients["auth"]
    working = auth_client._client
    auth_client._client = auth_client._build(httpx.MockTransport(down))
    try:
        assert client.get("/api/restocks", headers=admin_headers).status_code == 502
        public = client.get("/api/products", headers=admin_headers)
        assert public.status_code == 200
        assert all(p["cost_price"] is None for p in public.json())
    finally:
        auth_client._client.close()
        auth_client._client = working
    assert client.get("/api/restocks", headers=admin_headers).status_code == 200
