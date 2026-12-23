from contextlib import asynccontextmanager

from fastapi import FastAPI

from kiosk_common.app import create_base_app
from kiosk_common.audit import audit_sink
from kiosk_common.auth import AuthVerifier, introspect_resolver
from kiosk_common.db import Database
from kiosk_common.http import ServiceClient
from kiosk_common.outbox import OutboxRelay
from kiosk_common.timeutil import utcnow
from order_service import money_routers
from order_service.config import Config
from order_service.models import Base, Outbox
from order_service.routers import (
    RESERVATION_CANCEL_TOPIC,
    RESERVATION_PENDING_TOPIC,
    STOCK_RELEASE_TOPIC,
    internal,
    router,
)


class OrderRelay(OutboxRelay):
    def flush(self) -> int:
        # Claim expired reservations durably before any HTTP call. Even if
        # the catalog response is lost or this process dies after delivery,
        # checkout can no longer consume a cancellation as a pending order.
        with self.database.session() as db:
            db.query(Outbox).filter(
                Outbox.topic == RESERVATION_PENDING_TOPIC,
                Outbox.sent_at.is_(None),
                Outbox.created_at <= utcnow(),
            ).update({"topic": RESERVATION_CANCEL_TOPIC}, synchronize_session=False)
            db.commit()
        return super().flush()


def stock_release_sink(catalog: ServiceClient):
    def send(events: list[dict]) -> None:
        for event in events:
            payload = {"items": event["items"]}
            if "operation_id" in event:
                payload["operation_id"] = event["operation_id"]
            catalog.post("/internal/stock/release", json=payload)

    return send


def reservation_cancel_sink(catalog: ServiceClient):
    def send(events: list[dict]) -> None:
        for event in events:
            catalog.post("/internal/stock/cancel-reservation", json=event)

    return send


def create_app(config: Config | None = None) -> FastAPI:
    config = config or Config()
    database = Database(config.database_url)
    token, timeout = config.internal_token, config.upstream_timeout_seconds
    clients = {
        "auth": ServiceClient("auth service", config.auth_service_url, token, timeout),
        "audit": ServiceClient("audit service", config.audit_service_url, token, timeout),
        "catalog": ServiceClient("catalog service", config.catalog_service_url, token, timeout),
        "customers": ServiceClient("customer service", config.customer_service_url, token, timeout),
        "settings": ServiceClient("settings service", config.settings_service_url, token, timeout),
    }
    relay = OrderRelay(
        database,
        Outbox,
        {
            "audit": audit_sink(clients["audit"]),
            STOCK_RELEASE_TOPIC: stock_release_sink(clients["catalog"]),
            RESERVATION_CANCEL_TOPIC: reservation_cancel_sink(clients["catalog"]),
        },
        config.outbox_interval_seconds,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        database.create_schema(Base.metadata)
        relay.start()
        yield
        relay.stop()
        database.dispose()

    app = create_base_app(config, "Kiosk Order Service", lifespan)
    app.state.database = database
    app.state.auth = AuthVerifier(
        config.secret_key, config.algorithm, introspect_resolver(clients["auth"]), config.auth_cache_seconds
    )
    app.state.clients = clients
    app.state.relay = relay
    app.include_router(router)
    app.include_router(internal)
    app.include_router(money_routers.purchases)
    app.include_router(money_routers.extra_payments)
    app.include_router(money_routers.internal)
    return app
