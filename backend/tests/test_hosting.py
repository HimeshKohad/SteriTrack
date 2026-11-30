"""Hosted routes must preserve API errors and refuse insecure production settings."""
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite://")

from fastapi import FastAPI
from pydantic import ValidationError
from app.frontend import mount_frontend
from app.settings import Settings
from tests import test_http
from unittest.mock import patch


class HostingTests(unittest.TestCase):
    request = test_http.HttpTests.request

    def test_spa_fallback_preserves_api_and_asset_errors(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            (directory / "index.html").write_text("<html>SteriTrack</html>", encoding="utf-8")
            hosted = FastAPI()
            @hosted.get("/api/example")
            def example():
                return {"status": "ok"}
            mount_frontend(hosted, directory)
            self.cookies = {}
            with patch("tests.test_http.app", hosted):
                for path in ["/", "/workspace/order/123"]:
                    status, body = self.request("GET", path)
                    self.assertEqual(status, 200)
                    self.assertIn(b"SteriTrack", body)
                self.assertEqual(self.request("GET", "/api/example"), (200, {"status": "ok"}))
                for path in ["/api", "/api/unknown", "/assets/missing.js", "/../secret.txt"]:
                    self.assertEqual(self.request("GET", path)[0], 404, path)
                self.assertEqual(self.request("POST", "/workspace")[0], 405)
            with self.assertRaises(RuntimeError):
                mount_frontend(FastAPI(), directory / "missing")

    def test_production_configuration(self):
        values = dict(_env_file=None, environment="production", database_url="postgresql+psycopg://user@host/db",
                      frontend_origin="https://steritrack.example", session_cookie_secure=True)
        self.assertTrue(Settings(**values).session_cookie_secure)
        for override in [dict(session_cookie_secure=False), dict(frontend_origin="http://localhost:5173"),
                         dict(database_url="sqlite://"), dict(environment="typo")]:
            with self.assertRaises(ValidationError):
                Settings(**(values | override))
