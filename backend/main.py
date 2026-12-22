"""
Nativity.ai API: AI video localization for Indian languages.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from config import settings
from routes.shorts import router as shorts_router
from routes.video import router as video_router
from services.db_service import db_service
from services.ffmpeg_service import ffmpeg_service
from services.gemini_service import gemini_service
from services.s3_service import s3_service


def service_status() -> dict:
    return {
        "gemini": gemini_service.is_configured(),
        "storage": s3_service.is_configured() and bool(settings.R2_PUBLIC_URL),
        "database": db_service.is_configured(),
        "ffmpeg": ffmpeg_service.is_available(),
    }


@asynccontextmanager
async def lifespan(app: FastAPI):
    status = service_status()
    print("Nativity.ai starting: " + ", ".join(f"{k}={'ok' if v else 'MISSING'}" for k, v in status.items()))
    for issue in settings.validate()["issues"]:
        print(f"  config: {issue}")
    yield


app = FastAPI(title="Nativity.ai API", version="2.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(video_router)
app.include_router(shorts_router)


@app.exception_handler(Exception)
async def unhandled_exception(request: Request, exc: Exception):
    """
    Unhandled errors skip CORSMiddleware, so the browser would report a
    misleading CORS error. Add the CORS headers here for allowed origins.
    """
    print(f"Unhandled error on {request.method} {request.url.path}: {exc!r}")
    headers = {}
    origin = request.headers.get("origin")
    if origin and origin in settings.CORS_ORIGINS:
        headers = {"Access-Control-Allow-Origin": origin, "Access-Control-Allow-Credentials": "true", "Vary": "Origin"}
    return JSONResponse(status_code=500, content={"detail": "Internal server error"}, headers=headers)


@app.get("/")
def root():
    return {"message": "Nativity.ai API is running", "status": "healthy"}


@app.get("/api/health")
def health_check():
    status = service_status()
    return {
        "status": "ok" if all(status.values()) else "degraded",
        "services": {name: "ready" if ok else "not configured" for name, ok in status.items()},
        "models": gemini_service.models,
        "supported_languages": settings.SUPPORTED_LANGUAGES,
        "configuration": settings.validate(),
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
