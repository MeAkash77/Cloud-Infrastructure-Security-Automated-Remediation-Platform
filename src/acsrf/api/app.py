"""FastAPI application factory for the ACSRF Dashboard API.

Usage:
    from acsrf.api.app import create_app
    app = create_app()

Or via CLI:
    acsrf serve --port 8000
"""
from __future__ import annotations

from dotenv import load_dotenv
from fastapi import FastAPI, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import APIKeyHeader

from acsrf.api.security import (
    get_current_api_key,
    verify_api_key,
)

from acsrf.api.routes.health import router as health_router
from acsrf.api.routes.graph import router as graph_router
from acsrf.api.routes.pipeline import router as pipeline_router
from acsrf.api.routes.findings import router as findings_router
from acsrf.api.routes.artifacts import router as artifacts_router, ops_router


def create_app() -> FastAPI:
    """Build and configure the FastAPI application."""

    # Ensure .env variables are loaded
    load_dotenv()

    app = FastAPI(
        title="ACSRF Dashboard API",
        description="REST + SSE API for the Agentic Cloud Security & Remediation Framework",
        version="0.1.0",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
    )

    # CORS — allow the Vite dev server (default port 5173)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",   # Vite dev
            "http://localhost:3000",   # Alternative dev port
            "http://127.0.0.1:5173",
            "http://127.0.0.1:3000",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Register route modules
    app.include_router(health_router)
    app.include_router(graph_router, dependencies=[Depends(get_current_api_key)])
    app.include_router(pipeline_router) # Uses Depends internally for BOLA
    app.include_router(findings_router, dependencies=[Depends(get_current_api_key)])
    app.include_router(artifacts_router, dependencies=[Depends(get_current_api_key)])
    app.include_router(ops_router, dependencies=[Depends(get_current_api_key)])

    @app.get("/")
    def root():
        return {
            "service": "ACSRF Dashboard API",
            "version": "0.1.0",
            "docs": "/docs",
        }

    # Add health check endpoint without auth
    @app.get("/health")
    def health():
        return {"status": "healthy"}

    return app
