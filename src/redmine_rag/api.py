"""FastAPI application for Redmine similar ticket search."""

from __future__ import annotations

import contextlib
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Literal, cast

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from redmine_rag.config import AppConfig, load_app_config
from redmine_rag.db import init_db
from redmine_rag.embedding import RuriEncoder, TextEncoder
from redmine_rag.search import SearchEngine

LOCAL_ALLOWED_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "::1"})
STATIC_DIR = Path(__file__).resolve().parent / "static"


class SearchRequest(BaseModel):
    """Request payload for POST /search."""

    query: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=50)
    category: str | None = None

    @field_validator("query")
    @classmethod
    def _validate_non_blank_query(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("query must not be empty")
        return stripped

    @field_validator("category")
    @classmethod
    def _normalize_category(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped if stripped else None


class CustomFieldItem(BaseModel):
    """Structured custom field entry included in SearchResultItem."""

    name: str
    value: str


class SearchResultItem(BaseModel):
    """Single ticket hit in POST /search response."""

    issue_id: int
    title: str
    url: str
    score: float
    updated_on: str
    category: str | None = None
    custom_fields: list[CustomFieldItem] = Field(default_factory=list)
    snippet: str


class SearchResponse(BaseModel):
    """Response payload for POST /search."""

    results: list[SearchResultItem]


class CategoriesResponse(BaseModel):
    """Response payload for GET /categories."""

    categories: list[str]


class HealthResponse(BaseModel):
    """Response payload for GET /health."""

    status: Literal["ok"] = "ok"
    issues: int


class ReloadResponse(BaseModel):
    """Response payload for POST /admin/reload."""

    status: Literal["ok"] = "ok"
    issues: int


def _get_engine(request: Request) -> SearchEngine:
    return cast(SearchEngine, request.app.state.engine)


def create_app(
    config: AppConfig | None = None,
    *,
    encoder: TextEncoder | None = None,
    load_on_startup: bool = True,
) -> FastAPI:
    """Create and configure the FastAPI application."""

    @contextlib.asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        cfg = config if config is not None else load_app_config()
        init_db(cfg.db_path)
        active_encoder = (
            encoder
            if encoder is not None
            else RuriEncoder(model_name=cfg.model_name, device=cfg.device)
        )
        engine = SearchEngine(
            cfg.db_path,
            active_encoder,
            max_text_length=cfg.max_text_length,
            snippet_length=cfg.snippet_length,
        )
        if load_on_startup:
            engine.reload()
        application.state.config = cfg
        application.state.engine = engine
        yield

    application = FastAPI(title="redmine-rag", version="0.1.0", lifespan=lifespan)

    @application.post("/search", response_model=SearchResponse)
    def search_issues(payload: SearchRequest, request: Request) -> SearchResponse:
        engine = _get_engine(request)
        hits = engine.search(
            payload.query,
            top_k=payload.top_k,
            category=payload.category,
        )
        return SearchResponse(
            results=[
                SearchResultItem(
                    issue_id=hit.issue_id,
                    title=hit.title,
                    url=hit.url,
                    score=hit.score,
                    updated_on=hit.updated_on,
                    category=hit.category,
                    custom_fields=[
                        CustomFieldItem(name=name, value=value)
                        for name, value in hit.custom_fields
                    ],
                    snippet=hit.snippet,
                )
                for hit in hits
            ]
        )

    @application.get("/categories", response_model=CategoriesResponse)
    def list_categories(request: Request) -> CategoriesResponse:
        engine = _get_engine(request)
        return CategoriesResponse(categories=list(engine.categories))

    @application.post("/admin/reload", response_model=ReloadResponse)
    def reload_index(request: Request) -> ReloadResponse:
        client_host = request.client.host if request.client is not None else None
        if client_host not in LOCAL_ALLOWED_HOSTS:
            raise HTTPException(status_code=403, detail="Forbidden: local access only")
        engine = _get_engine(request)
        count = engine.reload()
        return ReloadResponse(issues=count)

    @application.get("/health", response_model=HealthResponse)
    def health_check(request: Request) -> HealthResponse:
        engine = _get_engine(request)
        return HealthResponse(issues=engine.issue_count)

    application.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return application


app = create_app()


def main() -> None:
    """Start the Uvicorn server with single-worker configuration."""
    cfg = load_app_config()
    uvicorn.run(
        "redmine_rag.api:app",
        host=cfg.host,
        port=cfg.port,
        workers=1,
    )
