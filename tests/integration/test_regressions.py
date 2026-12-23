"""Regressions: one test per fixed bug (each fails without its fix)."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import httpx
import pytest

from kiosk_common.outbox import RETENTION, publish
from kiosk_common.timeutil import utcnow
from order_service import routers as order_routers
from order_service.models import Order, Outbox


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


def _checkout(client, product, quantity=1):
    items = [{"product_id": product["id"], "quantity": quantity}]
    return client.post("/api/orders", json={"customer_username": "unlucky", "items": items})


def _open_cancellations(stack):
    with stack.apps["orders"].state.database.session() as db:
        topics = (order_routers.RESERVATION_PENDING_TOPIC, order_routers.RESERVATION_CANCEL_TOPIC)
        return db.query(Outbox).filter(Outbox.topic.in_(topics), Outbox.sent_at.is_(None)).count()


@pytest.mark.parametrize("arrives", ["before the cancellation", "after the cancellation", "never"])
def test_a_reservation_that_times_out_gives_the_stock_back(client, stack, monkeypatch, arrives):
    stack.flush_outboxes()
    cola = _product(client, "Cola")
    catalog = stack.apps["orders"].state.clients["catalog"]
    post, late = catalog.post, []

    def timing_out(path, json=None, **kwargs):
        if path == "/internal/stock/reserve":
            if arrives == "before the cancellation":
                post(path, json=json, **kwargs)
            late.append(json)
            raise order_routers.UpstreamError("catalog service", 503, "timed out", unreachable=True)
        return post(path, json=json, **kwargs)

    monkeypatch.setattr(catalog, "post", timing_out)
    assert _checkout(client, cola, 2).status_code == 502
    stack.flush_outboxes()
    if arrives == "after the cancellation":
        with pytest.raises(order_routers.UpstreamError, match="409"):
            post("/internal/stock/reserve", json=late[0])
    stack.flush_outboxes()
    assert _product(client, "Cola")["stock"] == cola["stock"]
    assert _open_cancellations(stack) == 0
    # A repeated delivery changes nothing.
    post("/internal/stock/cancel-reservation", json=late[0])
    assert _product(client, "Cola")["stock"] == cola["stock"]


def test_a_crash_between_reservation_and_order_gives_the_stock_back(client, stack, monkeypatch):
    stack.flush_outboxes()
    cola = _product(client, "Cola")
    with stack.apps["orders"].state.database.session() as db:
        items = [{"product_id": cola["id"], "quantity": 3}]
        _, reservation_id = order_routers._queue_reservation_cancel(db, items)
    catalog = stack.apps["orders"].state.clients["catalog"]
    catalog.post("/internal/stock/reserve", json={"items": items, "reservation_id": reservation_id})
    stack.flush_outboxes()
    assert _product(client, "Cola")["stock"] == cola["stock"] - 3, "a checkout in progress is left alone"
    later = utcnow() + order_routers.CHECKOUT_DEADLINE
    monkeypatch.setattr("order_service.main.utcnow", lambda: later)
    monkeypatch.setattr("kiosk_common.outbox.utcnow", lambda: later)
    stack.flush_outboxes()
    assert _product(client, "Cola")["stock"] == cola["stock"]


def test_an_order_is_not_written_once_its_reservation_was_cancelled(client, stack, monkeypatch):
    stack.flush_outboxes()
    cola = _product(client, "Cola")
    monkeypatch.setattr(order_routers, "CHECKOUT_DEADLINE", timedelta(0))
    catalog = stack.apps["orders"].state.clients["catalog"]
    post = catalog.post

    def slow(path, json=None, **kwargs):
        answer = post(path, json=json, **kwargs)
        if path == "/internal/stock/reserve":
            stack.apps["orders"].state.relay.flush()
        return answer

    monkeypatch.setattr(catalog, "post", slow)
    with stack.apps["orders"].state.database.session() as db:
        before = db.query(Order).count()
        assert _checkout(client, cola).status_code == 503
        assert db.query(Order).count() == before
    assert _product(client, "Cola")["stock"] == cola["stock"]


def test_successful_and_refused_checkouts_leave_nothing_to_cancel(client, stack):
    stack.flush_outboxes()
    cola = _product(client, "Cola")
    assert _checkout(client, cola).status_code == 201
    assert _checkout(client, cola, cola["stock"]).status_code == 400
    stack.flush_outboxes()
    assert _open_cancellations(stack) == 0
    assert _product(client, "Cola")["stock"] == cola["stock"] - 1


def test_old_delivered_events_are_deleted(stack):
    app = stack.apps["orders"]
    old = utcnow() - RETENTION - timedelta(minutes=1)
    with app.state.database.session() as db:
        rows = [publish(db, Outbox, "prune-test", {"n": n}, not_before=old) for n in range(3)]
        rows[0].sent_at, rows[1].sent_at = old, utcnow()
        db.commit()
        assert app.state.relay.prune() == 1
        left = db.query(Outbox).filter(Outbox.topic == "prune-test")
        assert [row.payload for row in left.order_by(Outbox.id)] == ['{"n": 1}', '{"n": 2}']
        left.delete()
        db.commit()


def test_customer_calendar_uses_browser_zone(client, stack, admin_headers):
    from datetime import datetime

    order = _buy(client, "localcalendar", (_product(client, "Cola"), 1))
    with stack.apps["orders"].state.database.session() as db:
        db.get(Order, order["id"]).created_at = datetime(2026, 6, 30, 22, 30)
        db.commit()

    url = "/api/customers/localcalendar"
    headers = {"X-Time-Zone": "Europe/Stockholm"}
    stats = client.get(url, headers=headers).json()["stats"]
    assert stats["orders_per_month"][0]["month"] == "2026-07"
    assert stats["busiest_day"] == "Wed"
    customers = client.get("/api/customers", headers={**admin_headers, **headers}).json()
    assert next(c["stats"] for c in customers if c["username"] == "localcalendar") == stats
    for extra in ({}, {"X-Time-Zone": "Not/AZone"}):
        utc_stats = client.get(url, headers=extra).json()["stats"]
        assert utc_stats["orders_per_month"][0]["month"] == "2026-06"
        assert utc_stats["busiest_day"] == "Tue"


def test_lost_cancellation_reply_cannot_turn_into_a_sale(client, stack, monkeypatch):
    stack.flush_outboxes()
    cola = _product(client, "Cola")
    orders = stack.apps["orders"].state
    catalog = orders.clients["catalog"]
    post = catalog.post
    later = utcnow() + order_routers.CHECKOUT_DEADLINE + timedelta(seconds=1)
    # The relay can be on another replica. Keep checkout's clock behind it
    # to prove the durable state transition, independent of the deadline check.
    monkeypatch.setattr("order_service.main.utcnow", lambda: later)
    monkeypatch.setattr("kiosk_common.outbox.utcnow", lambda: later)

    def lose_reply(path, json=None, **kwargs):
        answer = post(path, json=json, **kwargs)
        if path == "/internal/stock/cancel-reservation":
            raise order_routers.UpstreamError("catalog service", 503, "reply lost", unreachable=True)
        if path == "/internal/stock/reserve":
            orders.relay.flush()
        return answer

    monkeypatch.setattr(catalog, "post", lose_reply)
    with orders.database.session() as db:
        before = db.query(Order).count()
        assert _checkout(client, cola).status_code == 503
        assert db.query(Order).count() == before
    assert _product(client, "Cola")["stock"] == cola["stock"]
    assert _open_cancellations(stack) == 1
    monkeypatch.setattr(catalog, "post", post)
    stack.flush_outboxes()
    assert _open_cancellations(stack) == 0
    assert _product(client, "Cola")["stock"] == cola["stock"]
