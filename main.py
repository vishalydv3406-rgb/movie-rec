"""Compatibility entry point for uvicorn main:app."""

from backend.main import create_app

app = create_app()
