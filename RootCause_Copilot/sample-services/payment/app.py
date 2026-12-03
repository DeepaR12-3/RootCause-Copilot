"""Payment: records payments in the shop database."""
import os

from db import ensure_schema, run_query
from pydantic import BaseModel
from shop_common import create_service, require_int_env

NAME = "payment"
require_int_env("PAYMENT_TIMEOUT_SECONDS", "5")
if os.environ.get("CRASH_ON_START") == "1":
    raise RuntimeError("unrecoverable state while loading payment ledger")

app, faults, tracer, logger = create_service(NAME)


class Payment(BaseModel):
    product_id: int
    amount: int


@app.on_event("startup")
def prepare_database() -> None:
    ensure_schema(logger)


@app.post("/pay")
def pay(payment: Payment) -> dict:
    rows = run_query(
        NAME,
        logger,
        "INSERT INTO payments (product_id, amount) VALUES (%s, %s) RETURNING id",
        (payment.product_id, payment.amount),
    )
    return {"payment_id": rows[0][0]}
