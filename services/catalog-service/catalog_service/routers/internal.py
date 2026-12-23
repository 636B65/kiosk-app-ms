"""Endpoints for the other services (never exposed through the gateway)."""

from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, text
from sqlalchemy.orm import Session, joinedload

from catalog_service.models import Product, StockAdjustment
from catalog_service.schemas import (
    ProductInternalOut,
    ReservationCancelRequest,
    ReserveResult,
    StockAdjustmentOut,
    StockReleaseRequest,
    StockReserveRequest,
)
from kiosk_common.db import get_db
from kiosk_common.internal import require_internal
from kiosk_common.timeutil import parse_dt

router = APIRouter(prefix="/internal", tags=["internal"], dependencies=[Depends(require_internal)])


def _internal_out(product: Product) -> ProductInternalOut:
    out = ProductInternalOut.model_validate(product)
    return out.model_copy(
        update={
            "effective_price": product.effective_price,
            "is_low_stock": product.is_low_stock,
            "category_name": product.category.name if product.category else "",
        }
    )


def _claim(db: Session, table: str, column: str, key: str) -> bool:
    """Insert ``key``; False if it is there already.

    SQLite and PostgreSQL both arbitrate duplicate requests on the unique key:
    the second one waits until the first has committed or rolled back.
    """
    result = db.execute(
        text(f"INSERT INTO {table} ({column}) VALUES (:key) ON CONFLICT ({column}) DO NOTHING"), {"key": key}
    )
    return result.rowcount == 1


def _give_back(db: Session, items) -> None:
    for item in sorted(items, key=lambda line: line.product_id):
        db.execute(
            text("UPDATE products SET stock = stock + :quantity WHERE id = :product_id"),
            {"product_id": item.product_id, "quantity": item.quantity},
        )


@router.post("/stock/reserve", response_model=ReserveResult)
def reserve_stock(data: StockReserveRequest, db: Session = Depends(get_db)):
    """Take stock for an order, all lines or none, and return the price snapshot.

    Each line is one SQL statement (``stock = stock - q WHERE stock >= q``) so
    simultaneous orders never overwrite each other; a line that cannot be
    fulfilled rolls back every line before it. Rows are locked in product order, so
    two orders with the same products in another order cannot deadlock on Postgres.
    """
    lines = []
    with db.begin():
        if data.reservation_id is not None and not _claim(db, "stock_reservations", "reservation_id", data.reservation_id):
            raise HTTPException(status_code=409, detail="The reservation was cancelled or already made")
        for position, item in sorted(enumerate(data.items), key=lambda line: line[1].product_id):
            product = db.get(Product, item.product_id)
            if not product or not product.is_active:
                raise HTTPException(status_code=400, detail=f"Product {item.product_id} not available")
            result = db.execute(
                text("UPDATE products SET stock = stock - :quantity WHERE id = :product_id AND stock >= :quantity"),
                {"product_id": product.id, "quantity": item.quantity},
            )
            if result.rowcount != 1:
                raise HTTPException(
                    status_code=400,
                    detail=f"Insufficient stock for '{product.name}' ({product.stock} left)",
                )
            lines.append((position, {
                "product_id": product.id,
                "product_name": product.name,
                "quantity": item.quantity,
                "unit_price": product.effective_price,
                "unit_cost": product.cost_price,
            }))
    return {"items": [line for _, line in sorted(lines, key=lambda entry: entry[0])]}


@router.post("/stock/release")
def release_stock(data: StockReleaseRequest, db: Session = Depends(get_db)):
    """Give the stock of a cancelled order back."""
    with db.begin():
        if data.operation_id is None or _claim(db, "stock_releases", "operation_id", data.operation_id):
            _give_back(db, data.items)
    return {"released": len(data.items)}


@router.post("/stock/cancel-reservation")
def cancel_reservation(data: ReservationCancelRequest, db: Session = Depends(get_db)):
    """Undo a reservation whose order was never written, whether or not it was made.

    The order service cannot know that after a timeout. A reservation that was
    made is given back once; one that has not arrived yet is refused when it does.
    """
    with db.begin():
        if not _claim(db, "stock_releases", "operation_id", data.reservation_id):
            return {"released": 0}
        if _claim(db, "stock_reservations", "reservation_id", data.reservation_id):
            return {"released": 0}  # nothing was reserved
        _give_back(db, data.items)
    return {"released": len(data.items)}


@router.get("/products", response_model=List[ProductInternalOut])
def list_all_products(
    ids: Optional[str] = Query(default=None, description="comma-separated product ids"),
    active_only: bool = False,
    db: Session = Depends(get_db),
):
    query = db.query(Product).options(joinedload(Product.category))
    if ids:
        wanted = [int(x) for x in ids.split(",") if x.strip().isdigit()]
        query = query.filter(Product.id.in_(wanted or [-1]))
    if active_only:
        query = query.filter(Product.is_active.is_(True))
    return [_internal_out(p) for p in query.order_by(Product.name, Product.id).all()]


@router.get("/adjustments", response_model=List[StockAdjustmentOut])
def list_adjustments(start: Optional[str] = None, end: Optional[str] = None, db: Session = Depends(get_db)):
    query = db.query(StockAdjustment)
    if start:
        query = query.filter(StockAdjustment.created_at >= parse_dt(start))
    if end:
        query = query.filter(StockAdjustment.created_at < parse_dt(end))
    return query.order_by(StockAdjustment.id).all()


@router.get("/stats")
def stats(db: Session = Depends(get_db)):
    return {
        "products": db.query(Product).count(),
        "active_products": db.query(Product).filter(Product.is_active).count(),
        "low_stock_products": (
            db.query(Product)
            .filter(Product.is_active, Product.stock <= func.coalesce(Product.low_stock_threshold, 0))
            .count()
        ),
    }
