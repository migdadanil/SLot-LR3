import json
import logging
import os
from typing import Annotated

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

CATALOG_URL = os.getenv("CATALOG_URL", "http://catalog:8000")
TIMEOUT = 5.0
logger = logging.getLogger("uvicorn.error")
app = FastAPI(title="SLot — учёт оборудования", version="1.0")


class ItemIn(BaseModel):
    name: str = Field(min_length=3, max_length=100)
    quantity: int = Field(ge=0, le=2147483647)


class QuantityUpdate(BaseModel):
    quantity: int = Field(ge=0, le=2147483647)


async def forward(method, path, payload=None, params=None):
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            response = await client.request(method, CATALOG_URL + path, json=payload, params=params)
    except httpx.TimeoutException:
        logger.warning("Catalog timeout: %s %s", method, path)
        raise HTTPException(status_code=503, detail="Сервис каталога не ответил вовремя")
    except httpx.RequestError:
        logger.warning("Catalog unavailable: %s %s", method, path)
        raise HTTPException(status_code=503, detail="Сервис каталога недоступен")

    if response.status_code >= 500:
        logger.warning("Catalog returned HTTP %s: %s %s", response.status_code, method, path)
        raise HTTPException(status_code=503, detail="Сервис каталога временно недоступен")
    try:
        data = response.json()
    except ValueError:
        logger.warning("Invalid catalog response: %s %s", method, path)
        raise HTTPException(status_code=502, detail="Некорректный ответ сервиса каталога")
    return JSONResponse(status_code=response.status_code, content=data)


@app.get("/", include_in_schema=False)
def index():
    return RedirectResponse("/docs")


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.get("/api/items")
async def items(min_quantity: Annotated[int | None, Query(ge=0, le=2147483647)] = None):
    params = {} if min_quantity is None else {"min_quantity": min_quantity}
    return await forward("GET", "/items", params=params)


@app.post("/api/items", status_code=201)
async def add_item(item: ItemIn):
    return await forward("POST", "/items", item.model_dump())


@app.patch("/api/items/{item_id}")
async def change_quantity(item_id: int, item: QuantityUpdate):
    return await forward("PATCH", f"/items/{item_id}", item.model_dump())


@app.get("/api/status")
async def status():
    # Catalog /healthz also runs SELECT 1 in PostgreSQL.
    try:
        response = await forward("GET", "/healthz")
        ready = response.status_code == 200 and json.loads(response.body) == {"status": "ok"}
    except HTTPException:
        ready = False
    return JSONResponse(
        status_code=200 if ready else 503,
        content={"status": "ok" if ready else "degraded", "gateway": "ok",
                 "catalog": "ok" if ready else "unavailable"},
    )
