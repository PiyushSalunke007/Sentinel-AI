from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.camera import router as camera_router
from app.api.incidents import router as incidents_router
from app.config import settings
from app.database import init_db


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title=settings.app_name,
    description="Intelligent Smart City Surveillance & Emergency Response Platform",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

app.include_router(incidents_router)
app.include_router(camera_router)


@app.get("/api/health")
def health() -> dict[str, str]:
    from app.database import ping_database

    database_ok = ping_database()
    return {
        "status": "online" if database_ok else "degraded",
        "service": settings.app_name,
        "database": "connected" if database_ok else "disconnected",
    }
