"""HTTP API."""

import logging
import os
import threading
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from mf_faq import respond
from mf_faq.assistant import Reply, reply
from mf_faq.chunks import chunks_path, load_chunks
from mf_faq.config import get_settings
from mf_faq.download import keep_updated
from mf_faq.embed import BgeEmbedder
from mf_faq.generate import GroqModel
from mf_faq.ingest.errors import SourceError
from mf_faq.ingest.registry import load_registry
from mf_faq.privacy import has_personal_data
from mf_faq.rate_limit import WINDOW_SECONDS, RateLimiter
from mf_faq.respond import Answer
from mf_faq.retrieve import check_index, load_index
from mf_faq.router import load_router
from mf_faq.text import normalise
from mf_faq.vectors import Vectors, vectors_path

log = logging.getLogger("mf_faq.requests")

STATIC = Path(__file__).parent / "static"  # Built from frontend/ by "npm run build"
# The page may only load its own files and call its own API.
PAGE_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; "
    "connect-src 'self'; font-src 'self'; img-src data:; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-cache",
}


class Question(BaseModel):
    question: str = Field(max_length=500)


class SchemeFacts(BaseModel):
    """What the page shows about a scheme without a question being asked."""

    id: str
    name: str
    source_url: str
    nav: str | None
    nav_as_of: date | None


class Health(BaseModel):
    status: Literal["ok", "stale", "error"]
    index_built_at: datetime | None = None
    stale_sources: list[str] = []
    # Links that a person still has to check, so users are not shown them yet.
    unchecked_links: list[str] = []


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    logging.basicConfig(format="%(levelname)s %(name)s %(message)s")
    log.setLevel(logging.INFO)
    logging.getLogger("mf_faq.download").setLevel(logging.INFO)
    # The server's own access log would record anything typed into a URL.
    logging.getLogger("uvicorn.access").disabled = True
    # At debug level the Groq SDK logs whole requests, including the question.
    logging.getLogger("groq").setLevel(logging.WARNING)

    settings = get_settings()
    registry = load_registry(settings.corpus_dir / "sources.yaml")
    index = load_index(settings.index_path)  # Refuse to start without data.
    check_index(index, registry)
    embedder = BgeEmbedder(settings.model_dir)
    vectors = Vectors(vectors_path(settings.index_path), embedder.version)
    vectors.check(index)
    load_chunks(chunks_path(settings.index_path), index)
    app.state.settings = settings
    app.state.registry = registry
    app.state.router = load_router(settings.corpus_dir, registry)
    app.state.embedder = embedder
    app.state.vectors = vectors
    # Without a key, only questions that the rules recognise are answered.
    app.state.llm = GroqModel(settings) if os.environ.get("GROQ_API_KEY") else None
    log.info("language model: %s", settings.groq_model if app.state.llm else "off, no GROQ_API_KEY")
    app.state.limiter = RateLimiter(settings.rate_limit_per_minute)
    stop = threading.Event()
    updates = None
    if settings.data_repo:
        updates = threading.Thread(
            target=keep_updated,
            args=(settings.data_repo, settings.index_path, registry, embedder, stop),
            name="data-updates",
            daemon=True,
        )
        updates.start()
    yield
    stop.set()
    if updates:
        updates.join(timeout=5)
    vectors.close()


app = FastAPI(title="Mutual Fund FAQ Assistant", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC, check_dir=False), name="static")


@app.exception_handler(RequestValidationError)
def invalid_request(_: Request, error: RequestValidationError) -> JSONResponse:
    """Replace the default message, which repeats what the user sent."""
    too_long = any(e["type"] == "string_too_long" for e in error.errors())
    answer = respond.TOO_LONG if too_long else respond.BAD_REQUEST
    return JSONResponse(answer.model_dump(mode="json"), status_code=422)


@app.get("/", include_in_schema=False)
def page() -> Response:
    if not (STATIC / "index.html").is_file():
        message = "The page has not been built. Run: cd frontend && npm ci && npm run build"
        return PlainTextResponse(message, status_code=503)
    return FileResponse(STATIC / "index.html", headers=PAGE_HEADERS)


@app.get("/api/schemes")
def schemes(request: Request) -> list[SchemeFacts]:
    state = request.app.state
    index = load_index(state.settings.index_path)

    return [
        SchemeFacts(
            id=scheme.id,
            name=scheme.name,
            source_url=index.scheme_page(scheme.id).url,
            nav=index.values[scheme.id, "nav"],
            nav_as_of=index.dates.get((scheme.id, "nav")),
        )
        for scheme in state.registry.schemes
    ]


@app.post("/api/ask")
def ask(body: Question, request: Request, response: Response) -> Answer:
    state = request.app.state
    if not state.limiter.allow(request.client.host if request.client else "unknown"):
        response.status_code = 429
        response.headers["Retry-After"] = str(WINDOW_SECONDS)
        return respond.TOO_MANY

    started = time.perf_counter()
    route_kind, scheme_id = "failed", None
    try:
        question = normalise(body.question)
        if has_personal_data(question):
            route_kind, result = "privacy", Reply(respond.PRIVACY)
        else:
            route = state.router.route(question)
            route_kind, scheme_id = route.kind, route.scheme_id
            index = load_index(state.settings.index_path)
            result = reply(
                question,
                route,
                index,
                state.settings.index_path,
                state.registry,
                state.router,
                state.llm,
                state.embedder,
                state.vectors,
            )
    except Exception as error:  # noqa: BLE001
        # Log only the type: the message or traceback could contain the question.
        log.error("failed error=%s", type(error).__name__)
        response.status_code = 500
        result = Reply(respond.FAILED)

    answer, usage = result.answer, result.usage
    if result.llm.startswith("failed"):
        log.error("language model unavailable %s", result.llm)
    log.info(
        "id=%s route=%s scheme=%s type=%s source=%s llm=%s tokens_in=%d tokens_out=%d"
        " tokens_cached=%d ms=%.0f",
        uuid.uuid4().hex[:12],
        route_kind,
        scheme_id,
        answer.type,
        answer.source_url,
        result.llm,
        usage.input,
        usage.output,
        usage.cached,
        (time.perf_counter() - started) * 1000,
    )
    return answer


@app.get("/api/health")
def health(request: Request, response: Response) -> Health:
    state = request.app.state
    try:
        index = load_index(state.settings.index_path)
    except SourceError:
        response.status_code = 503
        return Health(status="error")
    stale = index.stale_sources(state.settings.stale_after_days)
    indexed = {source.id for source in index.sources}
    return Health(
        status="stale" if stale else "ok",
        index_built_at=index.built_at,
        stale_sources=stale,
        unchecked_links=[s.id for s in state.registry.sources if s.id not in indexed],
    )
