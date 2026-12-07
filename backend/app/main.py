import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, ORJSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import STATIC_DIR
from .exness.manager import manager
from .routes import api, public

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("trendaq")


@asynccontextmanager
async def lifespan(app: FastAPI):
    from .analysis.worker import worker
    await manager.start()
    worker.start()
    yield
    worker.stop()
    await manager.stop()


app = FastAPI(title="Trendaq", default_response_class=ORJSONResponse, lifespan=lifespan, docs_url=None, redoc_url=None)
app.add_middleware(GZipMiddleware, minimum_size=1024)

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.update(SECURITY_HEADERS)
    return response
app.include_router(public)
app.include_router(api)


@app.get("/healthz")
async def healthz():
    return {"ok": True, "accounts": len(manager.accounts)}


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    return ORJSONResponse({"detail": exc.detail}, status_code=exc.status_code)


# ---- built frontend (SPA) ----
@app.get("/{path:path}", include_in_schema=False)
async def spa(path: str):
    if path.startswith("api/"):
        return ORJSONResponse({"detail": "Not found"}, status_code=404)
    f = (STATIC_DIR / path).resolve()
    if path and f.is_file() and STATIC_DIR.resolve() in f.parents:
        headers = {"Cache-Control": "public, max-age=31536000, immutable"} if path.startswith("assets/") else {}
        return FileResponse(f, headers=headers)
    index = STATIC_DIR / "index.html"
    if index.is_file():
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
    return ORJSONResponse({"detail": "Frontend build not found (run npm run build in frontend)"}, status_code=404)
