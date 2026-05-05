import hashlib
import pytest
import respx
import httpx
from livesync_shim.client import (
    LiveSyncClient,
    path_to_doc_id,
    content_to_chunk_id,
    _sha256,
)
from livesync_shim.config import Config


def make_config(obfuscation: bool = True) -> Config:
    return Config(
        couchdb_url="http://localhost:5984",
        couchdb_user="admin",
        couchdb_password="password",
        couchdb_database="testdb",
        use_path_obfuscation=obfuscation,
    )


# --- pure function tests ---

def test_path_to_doc_id_with_obfuscation():
    result = path_to_doc_id("notes/hello.md", use_obfuscation=True)
    assert result.startswith("f:")
    assert result == "f:" + _sha256("notes/hello.md")


def test_path_to_doc_id_without_obfuscation():
    result = path_to_doc_id("notes/hello.md", use_obfuscation=False)
    assert result == "notes/hello.md"


def test_path_to_doc_id_strips_leading_slash():
    assert path_to_doc_id("/notes/hello.md", use_obfuscation=False) == "notes/hello.md"


def test_content_to_chunk_id_determinism():
    content = "Hello, world!"
    assert content_to_chunk_id(content) == content_to_chunk_id(content)
    assert content_to_chunk_id(content).startswith("h:")
    assert content_to_chunk_id(content) == "h:" + _sha256(content)


def test_content_to_chunk_id_different_for_different_content():
    assert content_to_chunk_id("foo") != content_to_chunk_id("bar")


# --- LiveSyncClient tests using respx ---

BASE = "http://localhost:5984/testdb"


@respx.mock
def test_write_file_sends_chunk_and_file_doc():
    content = "# Hello"
    chunk_id = content_to_chunk_id(content)
    file_id = path_to_doc_id("notes/hello.md", use_obfuscation=True)

    # GET chunk -> 404 (new)
    respx.get(f"{BASE}/{chunk_id}").mock(return_value=httpx.Response(404))
    # PUT chunk
    respx.put(f"{BASE}/{chunk_id}").mock(return_value=httpx.Response(201, json={"ok": True, "id": chunk_id, "rev": "1-abc"}))
    # GET file doc -> 404 (new)
    respx.get(f"{BASE}/{file_id}").mock(return_value=httpx.Response(404))
    # PUT file doc
    put_file = respx.put(f"{BASE}/{file_id}").mock(return_value=httpx.Response(201, json={"ok": True, "id": file_id, "rev": "1-def"}))

    client = LiveSyncClient(make_config(obfuscation=True))
    result = client.write_file("notes/hello.md", content)

    assert result["id"] == file_id
    # Verify the file doc PUT contained children with the chunk_id
    sent = put_file.calls[0].request
    import json
    body = json.loads(sent.content)
    assert body["children"] == [chunk_id]
    assert body["type"] == "plain"
    assert body["deleted"] is False
    assert body["path"] == "notes/hello.md"


@respx.mock
def test_write_file_preserves_ctime_on_update():
    content = "# Hello"
    chunk_id = content_to_chunk_id(content)
    file_id = path_to_doc_id("notes/hello.md", use_obfuscation=True)
    existing_ctime = 1700000000000

    respx.get(f"{BASE}/{chunk_id}").mock(return_value=httpx.Response(404))
    respx.put(f"{BASE}/{chunk_id}").mock(return_value=httpx.Response(201, json={"ok": True, "id": chunk_id, "rev": "1-abc"}))
    respx.get(f"{BASE}/{file_id}").mock(return_value=httpx.Response(200, json={
        "_id": file_id, "_rev": "1-old", "ctime": existing_ctime, "mtime": 0,
        "path": "notes/hello.md", "type": "plain", "children": [], "deleted": False, "size": 0,
    }))
    put_file = respx.put(f"{BASE}/{file_id}").mock(return_value=httpx.Response(201, json={"ok": True, "id": file_id, "rev": "2-def"}))

    client = LiveSyncClient(make_config(obfuscation=True))
    client.write_file("notes/hello.md", content)

    import json
    body = json.loads(put_file.calls[0].request.content)
    assert body["ctime"] == existing_ctime
    assert body["_rev"] == "1-old"


@respx.mock
def test_read_file_reassembles_chunks():
    content = "# Hello world"
    chunk_id = content_to_chunk_id(content)
    file_id = path_to_doc_id("notes/hello.md", use_obfuscation=True)

    respx.get(f"{BASE}/{file_id}").mock(return_value=httpx.Response(200, json={
        "_id": file_id, "_rev": "1-abc", "path": "notes/hello.md",
        "type": "plain", "children": [chunk_id], "deleted": False,
        "ctime": 1000, "mtime": 2000, "size": len(content),
    }))
    respx.get(f"{BASE}/{chunk_id}").mock(return_value=httpx.Response(200, json={
        "_id": chunk_id, "type": "leaf", "data": content,
    }))

    client = LiveSyncClient(make_config(obfuscation=True))
    result = client.read_file("notes/hello.md")
    assert result == content


@respx.mock
def test_read_file_returns_none_when_not_found():
    file_id = path_to_doc_id("missing.md", use_obfuscation=True)
    respx.get(f"{BASE}/{file_id}").mock(return_value=httpx.Response(404))

    client = LiveSyncClient(make_config(obfuscation=True))
    assert client.read_file("missing.md") is None


@respx.mock
def test_read_file_returns_none_when_deleted():
    file_id = path_to_doc_id("notes/gone.md", use_obfuscation=True)
    respx.get(f"{BASE}/{file_id}").mock(return_value=httpx.Response(200, json={
        "_id": file_id, "deleted": True, "type": "plain", "children": [],
    }))

    client = LiveSyncClient(make_config(obfuscation=True))
    assert client.read_file("notes/gone.md") is None


@respx.mock
def test_delete_file_soft_deletes():
    file_id = path_to_doc_id("notes/hello.md", use_obfuscation=True)
    existing_doc = {
        "_id": file_id, "_rev": "1-abc", "path": "notes/hello.md",
        "type": "plain", "children": [], "deleted": False,
        "ctime": 1000, "mtime": 2000, "size": 0,
    }

    # _put calls _get first then PUT
    get_mock = respx.get(f"{BASE}/{file_id}").mock(side_effect=[
        httpx.Response(200, json=existing_doc),  # delete_file's _get
        httpx.Response(200, json=existing_doc),  # _put's internal _get
    ])
    put_mock = respx.put(f"{BASE}/{file_id}").mock(return_value=httpx.Response(201, json={"ok": True, "id": file_id, "rev": "2-def"}))

    client = LiveSyncClient(make_config(obfuscation=True))
    result = client.delete_file("notes/hello.md")
    assert result is True

    import json
    body = json.loads(put_mock.calls[0].request.content)
    assert body["deleted"] is True


@respx.mock
def test_delete_file_returns_false_when_not_found():
    file_id = path_to_doc_id("missing.md", use_obfuscation=True)
    respx.get(f"{BASE}/{file_id}").mock(return_value=httpx.Response(404))

    client = LiveSyncClient(make_config(obfuscation=True))
    assert client.delete_file("missing.md") is False


@respx.mock
def test_list_files_filters_correctly():
    chunk_id = content_to_chunk_id("data")
    file_id = path_to_doc_id("notes/hello.md", use_obfuscation=True)

    rows = [
        {"doc": {"_id": chunk_id, "type": "leaf"}},                          # h: prefix, should be filtered
        {"doc": {"_id": "_design/foo", "type": "plain"}},                    # _ prefix, should be filtered
        {"doc": {"_id": file_id, "type": "plain", "deleted": False, "path": "notes/hello.md"}},  # valid
        {"doc": {"_id": file_id + "x", "type": "plain", "deleted": True, "path": "notes/del.md"}},  # deleted
        {"doc": {"_id": "nof", "type": "plain", "deleted": False, "path": "nof.md"}},  # no f: prefix w/ obfuscation
    ]
    respx.get(f"{BASE}/_all_docs").mock(return_value=httpx.Response(200, json={"rows": rows}))

    client = LiveSyncClient(make_config(obfuscation=True))
    files = client.list_files()
    assert files == ["notes/hello.md"]
