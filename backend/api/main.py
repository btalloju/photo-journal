from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from api.routers import photos, posts, search, section_templates, tags, wrapped
from core.errors import (
    DuplicatePhotoError,
    DuplicateSlugError,
    DuplicateTagNameError,
    EmbeddedPhotoCritiqueError,
    NotFoundError,
)
from core.services import storage

app = FastAPI(title="Photo Journal API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# check_dir=False: the library root may not exist yet on a fresh checkout (created
# lazily on first import) — StaticFiles would otherwise refuse to mount.
app.mount(
    "/media", StaticFiles(directory=str(storage.library_root()), check_dir=False), name="media"
)


@app.exception_handler(NotFoundError)
async def not_found_handler(request: Request, exc: NotFoundError) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(EmbeddedPhotoCritiqueError)
async def embedded_critique_handler(
    request: Request, exc: EmbeddedPhotoCritiqueError
) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.exception_handler(DuplicateSlugError)
@app.exception_handler(DuplicatePhotoError)
@app.exception_handler(DuplicateTagNameError)
async def conflict_handler(
    request: Request, exc: DuplicateSlugError | DuplicatePhotoError | DuplicateTagNameError
) -> JSONResponse:
    return JSONResponse(status_code=409, content={"detail": str(exc)})


app.include_router(photos.router, prefix="/api/v1")
app.include_router(posts.router, prefix="/api/v1")
app.include_router(tags.router, prefix="/api/v1")
app.include_router(section_templates.router, prefix="/api/v1")
app.include_router(search.router, prefix="/api/v1")
app.include_router(wrapped.router, prefix="/api/v1")


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}
