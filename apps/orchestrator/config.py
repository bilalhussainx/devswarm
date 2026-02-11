import os
from pathlib import Path

from dotenv import load_dotenv

# Load .env from the project root (two levels up from apps/orchestrator)
_project_root = Path(__file__).resolve().parent.parent.parent
load_dotenv(_project_root / ".env")


class Settings:
    """Application settings read from environment variables."""

    # LLM
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "ollama")  # "ollama" or "claude"
    ANTHROPIC_API_KEY: str = os.getenv("ANTHROPIC_API_KEY", "")
    ANTHROPIC_MODEL: str = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-20250514")
    OLLAMA_BASE_URL: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "deepseek-coder-v2")

    # Triage model (small/fast 7B for classification)
    TRIAGE_MODEL: str = os.getenv("TRIAGE_MODEL", "qwen2.5-coder:7b")

    # Daemon
    DAEMON_ENABLED: bool = os.getenv("DAEMON_ENABLED", "false").lower() == "true"
    DAEMON_DEFAULT_POLL_INTERVAL: int = int(os.getenv("DAEMON_POLL_INTERVAL", "300"))

    # Server
    PORT: int = int(os.getenv("PORT", "8000"))

    # Database (use DATABASE_URL_ASYNC for SQLAlchemy async driver)
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL_ASYNC",
        os.getenv(
            "DATABASE_URL",
            "postgresql+asyncpg://devswarm:devswarm_local@localhost:5432/devswarm",
        ),
    )

    # Redis
    REDIS_URL: str = os.getenv("REDIS_URL", "redis://localhost:6379")

    # ChromaDB
    CHROMA_PERSIST_DIR: str = os.getenv("CHROMA_PERSIST_DIR", str(_project_root / "chroma_data"))

    @property
    def TARGET_REPO_PATH(self) -> str:
        raw = os.getenv("TARGET_REPO_PATH", "./demo-repo")
        p = Path(raw)
        if not p.is_absolute():
            p = _project_root / raw
        return str(p.resolve())

    @property
    def repo_path(self) -> Path:
        return Path(self.TARGET_REPO_PATH).resolve()

    def validate(self) -> None:
        if self.LLM_PROVIDER == "claude" and not self.ANTHROPIC_API_KEY:
            raise ValueError(
                "ANTHROPIC_API_KEY is required when LLM_PROVIDER=claude. "
                "Set it in your .env file or switch to LLM_PROVIDER=ollama."
            )


settings = Settings()
