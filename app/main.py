"""FastAPI application entrypoint for ResolveIQ."""

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.api.routes import router
from app.core.config import BASE_DIR, get_settings
from app.core.logging import configure_logging
from app.db.database import init_db, seed_default_users
from app.services.tickets import seed_default_tickets

configure_logging()
settings = get_settings()

# Fast startup: initialize SQLite schema + demo users/tickets (NO heavy ML load on boot!)
init_db()
seed_default_users()
seed_default_tickets()

app = FastAPI(
    title=f"{settings.app_name} — Enterprise IT Support Agentic RAG Copilot",
    description=settings.app_tagline,
    version="2.0.0",
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


app.include_router(router)
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "app_name": settings.app_name,
            "app_tagline": settings.app_tagline,
        },
    )
