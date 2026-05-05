import hashlib
import time
from typing import Optional
import httpx
from .config import Config


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _normalise_path(vault_path: str) -> str:
    return vault_path.strip("/").replace("\\", "/")


def path_to_doc_id(vault_path: str, use_obfuscation: bool) -> str:
    """Replicates LiveSync's path2id()."""
    normalised = _normalise_path(vault_path)
    if use_obfuscation:
        return "f:" + _sha256(normalised)
    return normalised


def content_to_chunk_id(content: str) -> str:
    return "h:" + _sha256(content)


class LiveSyncClient:
    def __init__(self, config: Config):
        self._cfg = config
        self._http = httpx.Client(
            base_url=f"{config.couchdb_url}/{config.couchdb_database}",
            auth=(config.couchdb_user, config.couchdb_password),
            timeout=30,
        )

    def _get(self, doc_id: str) -> Optional[dict]:
        r = self._http.get(f"/{doc_id}")
        if r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()

    def _put(self, doc: dict) -> dict:
        doc_id = doc["_id"]
        existing = self._get(doc_id)
        if existing:
            doc["_rev"] = existing["_rev"]
        r = self._http.put(f"/{doc_id}", json=doc)
        r.raise_for_status()
        return r.json()

    def write_file(self, vault_path: str, content: str) -> dict:
        now_ms = int(time.time() * 1000)

        # 1. Write chunk (content-addressable, idempotent)
        chunk_id = content_to_chunk_id(content)
        self._put({"_id": chunk_id, "type": "leaf", "data": content})

        # 2. Write file metadata doc
        file_id = path_to_doc_id(vault_path, self._cfg.use_path_obfuscation)
        existing = self._get(file_id)
        file_doc = {
            "_id":      file_id,
            "path":     _normalise_path(vault_path),
            "type":     "plain",
            "children": [chunk_id],
            "deleted":  False,
            "ctime":    existing.get("ctime", now_ms) if existing else now_ms,
            "mtime":    now_ms,
            "size":     len(content.encode("utf-8")),
        }
        if existing:
            file_doc["_rev"] = existing["_rev"]
        r = self._http.put(f"/{file_id}", json=file_doc)
        r.raise_for_status()
        return r.json()

    def read_file(self, vault_path: str) -> Optional[str]:
        file_id = path_to_doc_id(vault_path, self._cfg.use_path_obfuscation)
        doc = self._get(file_id)
        if doc is None or doc.get("deleted"):
            return None
        parts = []
        for chunk_id in doc.get("children", []):
            chunk = self._get(chunk_id)
            if chunk is None:
                raise RuntimeError(f"Missing chunk {chunk_id} for {vault_path}")
            parts.append(chunk["data"])
        return "".join(parts)

    def delete_file(self, vault_path: str) -> bool:
        file_id = path_to_doc_id(vault_path, self._cfg.use_path_obfuscation)
        doc = self._get(file_id)
        if doc is None:
            return False
        doc["deleted"] = True
        doc["mtime"] = int(time.time() * 1000)
        self._put(doc)
        return True

    def list_files(self) -> list[str]:
        r = self._http.get("/_all_docs", params={"include_docs": "true"})
        r.raise_for_status()
        paths = []
        for row in r.json().get("rows", []):
            doc = row.get("doc", {})
            doc_id = doc.get("_id", "")
            if doc_id.startswith(("h:", "_")):
                continue
            if self._cfg.use_path_obfuscation and not doc_id.startswith("f:"):
                continue
            if doc.get("deleted") or doc.get("type") != "plain":
                continue
            paths.append(doc.get("path", doc_id))
        return sorted(paths)

    def close(self):
        self._http.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
