"""Optional same-origin hosting of the compiled React application."""
from pathlib import Path

from fastapi import FastAPI
from starlette.exceptions import HTTPException
from starlette.staticfiles import StaticFiles


class FrontendFiles(StaticFiles):
    async def get_response(self, path, scope):
        # Never turn a missing API endpoint or asset into a successful HTML response.
        normalized = path.replace("\\", "/")
        if normalized == "api" or normalized.startswith("api/"):
            raise HTTPException(status_code=404)
        try:
            return await super().get_response(path, scope)
        except HTTPException as error:
            if error.status_code != 404 or Path(path).suffix or scope["method"] not in {"GET", "HEAD"}:
                raise
            return await super().get_response("index.html", scope)


def mount_frontend(app: FastAPI, directory: Path):
    if not (directory / "index.html").is_file():
        raise RuntimeError("Frontend build is missing. Run npm ci and npm run build at the repository root.")
    app.mount("/", FrontendFiles(directory=directory, html=True), name="frontend")
