import os
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

# Populates os.environ from backend/.env for local `make dev` runs, where
# nothing else injects it into the process environment. In Docker Compose,
# `env_file:` already does this before the process even starts, so this is a
# no-op there (load_dotenv never overrides an already-set os.environ value) --
# it only matters for the LIBRARY_ROOT_* lookup below, which reads raw
# os.environ rather than going through pydantic-settings' own .env parsing.
# The test suite sets PHOTOMANAGRR_IGNORE_DOTENV=1 so it never picks up a dev
# machine's real library roots (tests must only touch temp directories).
_IGNORE_DOTENV = os.environ.get("PHOTOMANAGRR_IGNORE_DOTENV") == "1"
if not _IGNORE_DOTENV:
    load_dotenv()

_ROOT_ENV_RE = re.compile(r"^LIBRARY_ROOT_(?P<key>[A-Z0-9_]+)_CONTAINER_PATH$")


@dataclass(frozen=True)
class LibraryRootConfig:
    key: str
    container_path: str
    label: str


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None if _IGNORE_DOTENV else ".env", extra="ignore")

    database_path: str = "/data/photomanagrr.sqlite"
    # Host directory shared with the Plex container (e.g. a subfolder of an
    # already Plex-mounted media tree) -- derivatives/ and plex-export/ both
    # live under here so Plex-visible symlinks can be relative and resolve
    # correctly even though this container and the Plex container mount the
    # shared parent at different absolute paths.
    family_media_container_path: str = "/data-media"
    backend_cors_origins: list[str] = ["http://localhost:5173"]
    exiftool_path: str = "exiftool"
    # debug | info | warning | error | critical
    log_level: str = "info"
    # pretty for local dev; the Docker image sets LOG_FORMAT=json.
    log_format: Literal["json", "pretty"] = "pretty"

    @property
    def library_roots(self) -> list[LibraryRootConfig]:
        """Library roots are declared via LIBRARY_ROOT_<KEY>_CONTAINER_PATH env vars
        (one per docker-compose volume mount), not stored authoritatively in the DB --
        adding a root always requires a new volume line + container restart regardless,
        so env vars are the source of truth and the DB just mirrors/labels them."""
        roots = []
        for env_name in sorted(os.environ):
            match = _ROOT_ENV_RE.match(env_name)
            if not match:
                continue
            key = match.group("key")
            container_path = os.environ[env_name]
            label = os.environ.get(f"LIBRARY_ROOT_{key}_LABEL", key.replace("_", " ").title())
            roots.append(LibraryRootConfig(key=key, container_path=container_path, label=label))
        return roots

    @property
    def photomanagrr_media_root(self) -> str:
        return os.path.join(self.family_media_container_path, "photomanagrr")

    @property
    def derivatives_dir(self) -> str:
        return os.path.join(self.photomanagrr_media_root, "derivatives")

    @property
    def plex_export_dir(self) -> str:
        return os.path.join(self.photomanagrr_media_root, "plex-export")


@lru_cache
def get_settings() -> Settings:
    return Settings()
