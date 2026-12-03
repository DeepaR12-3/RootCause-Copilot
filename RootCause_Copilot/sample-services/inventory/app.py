"""Inventory: reads and reserves stock in the shop database."""
import os

from db import ensure_schema, run_query
from fastapi import HTTPException
from shop_common import create_service, require_int_env

NAME = "inventory"
require_int_env("STOCK_RESERVE_TTL_SECONDS", "300")
if os.environ.get("CRASH_ON_START") == "1":
    raise RuntimeError("unrecoverable state while loading inventory ledger")

app, faults, tracer, logger = create_service(NAME)


@app.on_event("startup")
def prepare_database() -> None:
    ensure_schema(logger)


@app.get("/products")
def products() -> list[dict]:
    rows = run_query(NAME, logger, "SELECT id, name, stock FROM products ORDER BY id")
    return [{"id": r[0], "name": r[1], "stock": r[2]} for r in rows]


@app.post("/reserve/{product_id}")
def reserve(product_id: int) -> dict:
    rows = run_query(
        NAME,
        logger,
        "UPDATE products SET stock = stock - 1 WHERE id = %s AND stock > 0 RETURNING stock",
        (product_id,),
    )
    if not rows:
        raise HTTPException(409, "out of stock")
    return {"remaining": rows[0][0]}
