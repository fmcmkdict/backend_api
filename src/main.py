from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from src.core.config import settings
from src.core.csrf import CSRFOriginMiddleware, normalize_origin
from src.api.router import api_router
from src.core.taskiq import broker


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not broker.is_worker_process:
        await broker.startup()
    yield
    if not broker.is_worker_process:
        await broker.shutdown()


app = FastAPI(title=settings.app_name, lifespan=lifespan)

# The one browser origin allowed to use the cookie session.
frontend_origin = normalize_origin(settings.frontend_url)
if frontend_origin is None:
    raise RuntimeError("FRONTEND_URL must be an http(s) URL.")

# Rejects state-changing requests sent by other sites. Added before CORS so
# that CORS stays the outer layer.
app.add_middleware(CSRFOriginMiddleware, trusted_origins=[frontend_origin])

# Credentialed browser calls (cookies) need an explicit origin, not "*".
app.add_middleware(
    CORSMiddleware,
    allow_origins=[frontend_origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)
