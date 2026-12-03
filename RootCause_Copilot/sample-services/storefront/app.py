"""Storefront: the entry point. Calls inventory and payment for each checkout."""
import os

import httpx
from fastapi import HTTPException
from pydantic import BaseModel
from shop_common import UpstreamClient, create_service, require_int_env

NAME = "storefront"
require_int_env("REQUEST_LIMIT_PER_MINUTE", "6000")
if os.environ.get("CRASH_ON_START") == "1":
    raise RuntimeError("unrecoverable state while loading storefront session store")

app, faults, tracer, logger = create_service(NAME)
inventory = UpstreamClient(NAME, "inventory", os.environ.get("INVENTORY_URL", "http://127.0.0.1:8102"), faults, logger)
payment = UpstreamClient(NAME, "payment", os.environ.get("PAYMENT_URL", "http://127.0.0.1:8103"), faults, logger)


class Checkout(BaseModel):
    product_id: int
    amount: int


@app.get("/products")
async def products() -> list:
    try:
        response = await inventory.request("GET", "/products")
    except httpx.TransportError as exc:
        raise HTTPException(502, "inventory unavailable") from exc
    if response.status_code >= 500:
        raise HTTPException(502, "inventory error")
    return response.json()


@app.post("/checkout")
async def checkout(order: Checkout) -> dict:
    try:
        reserved = await inventory.request("POST", f"/reserve/{order.product_id}")
        if reserved.status_code >= 500:
            raise HTTPException(502, "inventory error")
        if reserved.status_code != 200:
            raise HTTPException(409, "out of stock")
        paid = await payment.request("POST", "/pay", json=order.model_dump())
        if paid.status_code >= 500:
            raise HTTPException(502, "payment error")
    except httpx.TransportError as exc:
        raise HTTPException(502, "upstream unavailable") from exc
    return {"status": "ok", "payment": paid.json()}
