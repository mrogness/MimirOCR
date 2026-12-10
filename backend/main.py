"""API entry point. Native ML runtimes live exclusively in worker processes."""

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from backend.api.router import router as api_router
from backend.persistence.database import engine
from backend.persistence.models import Base


app = FastAPI()
app.include_router(api_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:1420",
        "http://127.0.0.1:1420",
        "tauri://localhost",
        "http://tauri.localhost",
        "https://tauri.localhost",
    ],
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1|tauri\.localhost)(:\d+)?$",
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)


@app.middleware("http")
async def allow_private_network_requests(request: Request, call_next) -> Response:
    """Add the private-network response header when the request explicitly asks for local-
    network access.
    """
    response = await call_next(request)
    if request.headers.get("access-control-request-private-network", "").lower() == "true":
        response.headers["Access-Control-Allow-Private-Network"] = "true"
    return response


@app.on_event("startup")
def startup_event() -> None:
    """Start parent-process monitoring and ensure the database tables exist when the API
    starts.
    """
    from backend.runtime.parent_watchdog import start_parent_watchdog
    start_parent_watchdog()
    Base.metadata.create_all(bind=engine)


@app.on_event("shutdown")
def shutdown_event() -> None:
    """Close tracked ML worker processes before the API finishes shutting down."""
    from backend.workers.client import stop_workers
    stop_workers()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.main:app", host="127.0.0.1", port=8080, reload=True, reload_dirs=["backend"])
