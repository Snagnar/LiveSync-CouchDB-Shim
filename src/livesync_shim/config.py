from dataclasses import dataclass
import os


@dataclass
class Config:
    couchdb_url: str = ""
    couchdb_user: str = ""
    couchdb_password: str = ""
    couchdb_database: str = ""
    use_path_obfuscation: bool = True

    @classmethod
    def from_env(cls) -> "Config":
        return cls(
            couchdb_url=os.environ["COUCHDB_URL"],
            couchdb_user=os.environ["COUCHDB_USER"],
            couchdb_password=os.environ["COUCHDB_PASSWORD"],
            couchdb_database=os.environ["COUCHDB_DATABASE"],
            use_path_obfuscation=os.environ.get("USE_PATH_OBFUSCATION", "true").lower() == "true",
        )
