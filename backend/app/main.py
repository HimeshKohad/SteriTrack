from fastapi import FastAPI
from pathlib import Path
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.auth import router as auth_router
from app.api.orders import router as orders_router
from app.api.reviews import router as reviews_router
from app.api.inventory import router as inventory_router
from app.api.admin import router as admin_router
from app.api.transactions import router as transactions_router
from app.database import engine
from app.settings import settings

app = FastAPI(title="SteriTrack API", version="0.1.0", description="Fictional MES/eDHR portfolio demonstration API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.frontend_origin],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "OPTIONS"],
    allow_headers=["Content-Type", "X-CSRF-Token"],
)
app.include_router(auth_router)
app.include_router(orders_router)
app.include_router(reviews_router)
app.include_router(inventory_router)
app.include_router(admin_router)
app.include_router(transactions_router)


@app.get("/api/health")
def health():
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return {"status": "ok", "service": "steritrack-api"}


if settings.serve_frontend:
    from app.frontend import mount_frontend
    mount_frontend(app, Path(__file__).resolve().parents[2] / "frontend" / "dist")

