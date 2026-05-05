# LiveSync CouchDB Shim

A FastAPI service and Python library that acts as a simple REST interface over CouchDB, translating plain path/content operations into Obsidian LiveSync's internal document format. Files written via the shim appear instantly in Obsidian vaults synced with the [Self-Hosted LiveSync](https://github.com/vrtmrz/obsidian-livesync) plugin.

## Why this exists

Obsidian LiveSync does not store files as raw blobs in CouchDB. Instead, it uses an internal format with:

- **Metadata documents** identified either by the plain vault path (e.g. `notes/hello.md`) or by an obfuscated ID (`f:<sha256(path)>`) when path obfuscation is enabled.
- **Content chunk documents** identified by `h:<sha256(content)>` (content-addressable, deduplicated).
- Specific fields (`type`, `children`, `ctime`, `mtime`, `size`, `deleted`) that LiveSync reads to sync files to the vault.

Writing a raw document to CouchDB without this structure will be ignored by the plugin. This shim handles the translation automatically.

## Installation

```bash
pip install livesync-shim
```

Or with [uv](https://github.com/astral-sh/uv):

```bash
uv add livesync-shim
```

## Library usage

Use `LiveSyncClient` directly in your Python code:

```python
from livesync_shim import LiveSyncClient, Config

config = Config(
    couchdb_url="http://localhost:5984",
    couchdb_user="admin",
    couchdb_password="secret",
    couchdb_database="my-vault",
    use_path_obfuscation=True,   # match your LiveSync plugin setting
)

with LiveSyncClient(config) as client:
    # Write a file
    client.write_file("notes/hello.md", "# Hello\n\nThis is synced via the shim.")

    # Read it back
    content = client.read_file("notes/hello.md")
    print(content)

    # List all files
    for path in client.list_files():
        print(path)

    # Soft-delete (marks as deleted, LiveSync propagates the deletion)
    client.delete_file("notes/hello.md")
```

## Server usage

### Environment variables

| Variable | Description |
|---|---|
| `COUCHDB_URL` | CouchDB base URL, e.g. `http://localhost:5984` |
| `COUCHDB_USER` | CouchDB admin username |
| `COUCHDB_PASSWORD` | CouchDB admin password |
| `COUCHDB_DATABASE` | Database name matching your LiveSync vault |
| `USE_PATH_OBFUSCATION` | `true` (default) or `false` — must match your LiveSync plugin setting |

### Running directly

```bash
export COUCHDB_URL=http://localhost:5984
export COUCHDB_USER=admin
export COUCHDB_PASSWORD=secret
export COUCHDB_DATABASE=my-vault

livesync-shim
# Listening on http://127.0.0.1:8042
```

### REST API

```bash
# List all files
curl http://127.0.0.1:8042/files

# Read a file
curl http://127.0.0.1:8042/files/notes/hello.md

# Write a file
curl -X PUT http://127.0.0.1:8042/files/notes/hello.md \
     -H 'Content-Type: application/json' \
     -d '{"content": "# Hello\n\nSynced via shim."}'

# Delete a file
curl -X DELETE http://127.0.0.1:8042/files/notes/hello.md
```

### systemd service

Copy `livesync-shim.service` to `/etc/systemd/system/`, edit `User` and `WorkingDirectory`, create `/opt/livesync-shim/.env` with the environment variables, then:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now livesync-shim
```

## Path obfuscation

Obsidian LiveSync has an optional "path obfuscation" setting that hashes vault paths before storing them in CouchDB. The shim replicates this behaviour via `path_to_doc_id(vault_path, use_obfuscation)`.

To check which setting your vault uses, open the Obsidian DevTools console (Ctrl+Shift+I) and run:

```js
app.plugins.plugins["obsidian-livesync"].settings.usePathObfuscation
```

Set `USE_PATH_OBFUSCATION` accordingly. A mismatch means the plugin will not recognise documents written by the shim.

## Development

```bash
uv sync --extra dev
uv run pytest
```

## License

MIT
