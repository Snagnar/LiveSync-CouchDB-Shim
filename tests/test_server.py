from unittest.mock import MagicMock, patch
import pytest
from fastapi.testclient import TestClient
from livesync_shim.server import app
from livesync_shim.client import LiveSyncClient


def make_test_client(mock_ls_client: MagicMock) -> TestClient:
    """Create a TestClient with the LiveSyncClient replaced by a mock."""
    with TestClient(app) as client:
        app.state.client = mock_ls_client
        yield client


@pytest.fixture
def mock_client():
    return MagicMock(spec=LiveSyncClient)


@pytest.fixture
def api(mock_client):
    # Patch _make_client so lifespan doesn't try to connect to CouchDB
    with patch("livesync_shim.server._make_client", return_value=mock_client):
        with TestClient(app) as client:
            yield client, mock_client


# --- list ---

def test_list_files_returns_newline_separated(api):
    client, mock = api
    mock.list_files.return_value = ["a/b.md", "c/d.md"]
    r = client.get("/files")
    assert r.status_code == 200
    assert r.text == "a/b.md\nc/d.md"


def test_list_files_empty(api):
    client, mock = api
    mock.list_files.return_value = []
    r = client.get("/files")
    assert r.status_code == 200
    assert r.text == ""


# --- read ---

def test_read_file_returns_content(api):
    client, mock = api
    mock.read_file.return_value = "# Hello"
    r = client.get("/files/notes/hello.md")
    assert r.status_code == 200
    assert r.text == "# Hello"
    mock.read_file.assert_called_once_with("notes/hello.md")


def test_read_file_404_when_not_found(api):
    client, mock = api
    mock.read_file.return_value = None
    r = client.get("/files/notes/missing.md")
    assert r.status_code == 404


# --- write ---

def test_write_file_returns_ok(api):
    client, mock = api
    mock.write_file.return_value = {"id": "f:abc123", "rev": "1-xyz"}
    r = client.put("/files/notes/hello.md", json={"content": "# Hello"})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["path"] == "notes/hello.md"
    assert body["id"] == "f:abc123"
    mock.write_file.assert_called_once_with("notes/hello.md", "# Hello")


def test_write_file_requires_content_field(api):
    client, mock = api
    r = client.put("/files/notes/hello.md", json={"wrong": "field"})
    assert r.status_code == 422


# --- delete ---

def test_delete_file_returns_ok(api):
    client, mock = api
    mock.delete_file.return_value = True
    r = client.delete("/files/notes/hello.md")
    assert r.status_code == 200
    assert r.json()["ok"] is True
    mock.delete_file.assert_called_once_with("notes/hello.md")


def test_delete_file_404_when_not_found(api):
    client, mock = api
    mock.delete_file.return_value = False
    r = client.delete("/files/notes/missing.md")
    assert r.status_code == 404
