from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from .config import Config
from .client import LiveSyncClient


def _make_client() -> LiveSyncClient:
    return LiveSyncClient(Config.from_env())


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.client = _make_client()
    yield
    app.state.client.close()


app = FastAPI(title="LiveSync Shim", lifespan=lifespan)


def _client(request: Request) -> LiveSyncClient:
    return request.app.state.client


class WriteBody(BaseModel):
    content: str


@app.get("/files", response_class=PlainTextResponse)
def list_files(request: Request) -> str:
    return "\n".join(_client(request).list_files())


@app.get("/files/{path:path}", response_class=PlainTextResponse)
def read_file(path: str, request: Request) -> str:
    content = _client(request).read_file(path)
    if content is None:
        raise HTTPException(404, f"Not found: {path}")
    return content


@app.put("/files/{path:path}")
def write_file(path: str, body: WriteBody, request: Request) -> dict:
    result = _client(request).write_file(path, body.content)
    return {"ok": True, "id": result.get("id"), "path": path}


@app.delete("/files/{path:path}")
def delete_file(path: str, request: Request) -> dict:
    if not _client(request).delete_file(path):
        raise HTTPException(404, f"Not found: {path}")
    return {"ok": True, "path": path}


def main():
    import uvicorn
    uvicorn.run("livesync_shim.server:app", host="127.0.0.1", port=8042, reload=False)
