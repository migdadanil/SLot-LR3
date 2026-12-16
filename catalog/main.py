import logging
import os
from contextlib import asynccontextmanager
from typing import Annotated

import psycopg
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from pydantic import BaseModel, Field

DB_URL = os.environ["DATABASE_URL"]
logger = logging.getLogger("uvicorn.error")


class ItemIn(BaseModel):
    name: str = Field(min_length=3, max_length=100)
    quantity: int = Field(ge=0, le=2147483647)


class QuantityUpdate(BaseModel):
    quantity: int = Field(ge=0, le=2147483647)


def connect():
    return psycopg.connect(DB_URL, row_factory=dict_row, connect_timeout=3)


@asynccontextmanager
async def lifespan(app: FastAPI):
    with connect() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS items (
            id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            name VARCHAR(100) NOT NULL,
            quantity INTEGER NOT NULL CHECK (quantity >= 0)
        )""")
    yield


app = FastAPI(title="SLot Catalog", lifespan=lifespan)


@app.exception_handler(psycopg.OperationalError)
async def database_unavailable(request, exc):
    logger.warning("Database unavailable during %s %s", request.method, request.url.path)
    return JSONResponse(status_code=503, content={"detail": "База данных временно недоступна"})


@app.get("/healthz")
def healthz():
    with connect() as conn:
        conn.execute("SELECT 1")
    return {"status": "ok"}


@app.get("/items")
def list_items(min_quantity: Annotated[int | None, Query(ge=0, le=2147483647)] = None):
    with connect() as conn:
        if min_quantity is None:
            return conn.execute("SELECT id, name, quantity FROM items ORDER BY id").fetchall()
        return conn.execute(
            "SELECT id, name, quantity FROM items WHERE quantity >= %s ORDER BY id",
            (min_quantity,),
        ).fetchall()


@app.post("/items", status_code=201)
def create_item(item: ItemIn):
    with connect() as conn:
        return conn.execute(
            "INSERT INTO items (name, quantity) VALUES (%s, %s) RETURNING id, name, quantity",
            (item.name, item.quantity),
        ).fetchone()


@app.patch("/items/{item_id}")
def update_quantity(item_id: int, item: QuantityUpdate):
    with connect() as conn:
        updated = conn.execute(
            "UPDATE items SET quantity = %s WHERE id = %s RETURNING id, name, quantity",
            (item.quantity, item_id),
        ).fetchone()
        if updated is None:
            raise HTTPException(status_code=404, detail="Оборудование не найдено")
        return updated
