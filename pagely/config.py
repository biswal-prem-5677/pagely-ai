"""Central configuration.

Order of precedence: values saved from the Settings page (stored in the database) >
environment variables / .env > defaults. Only the keys in OVERRIDABLE can be changed from the UI.
"""
from __future__ import annotations

import os
import sqlite3
import time
from dataclasses import dataclass, replace
from pathlib import Path

try:  # optional
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # pragma: no cover
    pass


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


def _bool(name: str, default: bool) -> bool:
    v = os.getenv(name)
    if v is None or v == "":
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Settings:
    # branding / behaviour (editable in the UI)
    business_name: str
    assistant_name: str
    support_email: str
    support_hours: str
    welcome_message: str
    brand_color: str
    industry: str
    guardrail: str          # "" | "medical"  (domain safety preset)
    default_mode: str       # customer | employee
    redact_logs: bool
    redact_llm: bool
    retention_days: int
    verify_with_llm: bool
    strict_verification: bool
    review_days: int
    daily_question_cap: int  # 0 = unlimited; protects the LLM bill
    # storage
    data_dir: Path
    # llm
    llm_provider: str
    gemini_api_key: str
    gemini_model: str
    openai_base_url: str
    openai_api_key: str
    openai_model: str
    # embeddings / retrieval
    embedding_backend: str
    embedding_model: str
    min_dense: float        # 0 = use the embedder's default
    reranker: str           # "" | cross-encoder model name
    # access
    admin_password: str
    employee_passcode: str
    allowed_origins: str
    rate_limit_per_min: int         # per client IP
    key_rate_limit_per_min: int     # per API key (all visitors together)
    trust_proxy_hops: int           # reverse proxies in front of the API (0 = ignore X-Forwarded-For)
    log_requests: bool
    entailment_model: str           # optional trained factual-consistency model (empty = off)
    entailment_threshold: float
    require_approval: bool          # new documents/owner answers wait for an approver
    allow_self_approval: bool       # one-person teams only
    # operations (environment only – these are secrets)
    escalation_webhook_url: str
    webhook_secret: str
    metrics_token: str
    # tuning
    top_k: int
    chunk_chars: int
    chunk_overlap: int
    max_upload_mb: int

    @property
    def db_path(self) -> Path:
        return self.data_dir / "pagely.db"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"


# key -> (caster, human label). These can be saved from Settings without touching .env
OVERRIDABLE: dict[str, type] = {
    "business_name": str, "assistant_name": str, "support_email": str, "support_hours": str,
    "welcome_message": str, "brand_color": str, "industry": str, "guardrail": str, "default_mode": str,
    "redact_logs": bool, "redact_llm": bool, "retention_days": int, "verify_with_llm": bool, "strict_verification": bool,
    "review_days": int, "daily_question_cap": int, "require_approval": bool,
}

_cache: dict = {"t": 0.0, "path": None, "vals": {}}


def _read_overrides(db_path: Path) -> dict:
    now = time.time()
    if _cache["path"] == str(db_path) and now - _cache["t"] < 0.5:
        return _cache["vals"]
    vals: dict = {}
    if db_path.exists():
        try:
            conn = sqlite3.connect(db_path, timeout=5)
            try:
                for k, v in conn.execute("SELECT key, value FROM meta WHERE key LIKE 'cfg.%'"):
                    vals[k[4:]] = v
            finally:
                conn.close()
        except sqlite3.Error:
            vals = {}
    _cache.update(t=now, path=str(db_path), vals=vals)
    return vals


def invalidate_settings_cache() -> None:
    _cache.update(t=0.0, path=None, vals={})


def _cast(kind: type, raw: str):
    if kind is bool:
        return raw.strip().lower() in ("1", "true", "yes", "on")
    if kind is int:
        try:
            return int(raw)
        except ValueError:
            return None
    return raw


def settings() -> Settings:
    """Read settings fresh each call (cheap; keeps tests and hot-reloads simple)."""
    data_dir = Path(os.getenv("PAGELY_DATA_DIR", "./data")).resolve()
    base = Settings(
        business_name=os.getenv("BUSINESS_NAME", "NexaCart"),
        assistant_name=os.getenv("ASSISTANT_NAME", "Pagely AI"),
        support_email=os.getenv("SUPPORT_EMAIL", "support@nexacart.example"),
        support_hours=os.getenv("SUPPORT_HOURS", "Mon-Sat, 9:00-18:00 IST"),
        welcome_message=os.getenv("WELCOME_MESSAGE", ""),
        brand_color=os.getenv("BRAND_COLOR", "#4f46e5"),
        industry=os.getenv("INDUSTRY", ""),
        guardrail=os.getenv("GUARDRAIL", ""),
        default_mode=os.getenv("DEFAULT_MODE", "customer"),
        redact_logs=_bool("REDACT_LOGS", True),
        redact_llm=_bool("REDACT_LLM", True),
        retention_days=_int("RETENTION_DAYS", 0),
        verify_with_llm=_bool("VERIFY_WITH_LLM", False),
        strict_verification=_bool("STRICT_VERIFICATION", False),
        review_days=_int("REVIEW_DAYS", 365),
        daily_question_cap=max(0, _int("DAILY_QUESTION_CAP", 0)),
        data_dir=data_dir,
        llm_provider=os.getenv("LLM_PROVIDER", "auto").lower(),
        gemini_api_key=os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY", ""),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.8-flash"),
        openai_base_url=os.getenv("OPENAI_BASE_URL", "").rstrip("/"),
        openai_api_key=os.getenv("OPENAI_API_KEY", ""),
        openai_model=os.getenv("OPENAI_MODEL", ""),
        embedding_backend=os.getenv("EMBEDDING_BACKEND", "auto").lower(),
        embedding_model=os.getenv("EMBEDDING_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"),
        min_dense=_float("MIN_DENSE", 0.0),
        reranker=os.getenv("RERANKER", ""),
        admin_password=os.getenv("ADMIN_PASSWORD", ""),
        employee_passcode=os.getenv("EMPLOYEE_PASSCODE", ""),
        allowed_origins=os.getenv("ALLOWED_ORIGINS", "*"),
        rate_limit_per_min=_int("RATE_LIMIT_PER_MIN", 30),
        key_rate_limit_per_min=_int("KEY_RATE_LIMIT_PER_MIN", 300),
        trust_proxy_hops=max(0, _int("TRUST_PROXY_HOPS", 0)),
        log_requests=_bool("LOG_REQUESTS", False),
        entailment_model=os.getenv("ENTAILMENT_MODEL", "").strip(),
        entailment_threshold=_float("ENTAILMENT_THRESHOLD", 0.5),
        require_approval=_bool("REQUIRE_APPROVAL", False),
        allow_self_approval=_bool("ALLOW_SELF_APPROVAL", False),
        escalation_webhook_url=os.getenv("ESCALATION_WEBHOOK_URL", "").strip(),
        webhook_secret=os.getenv("WEBHOOK_SECRET", ""),
        metrics_token=os.getenv("METRICS_TOKEN", ""),
        top_k=_int("TOP_K", 8),
        chunk_chars=_int("CHUNK_CHARS", 900),
        chunk_overlap=_int("CHUNK_OVERLAP", 150),
        max_upload_mb=_int("MAX_UPLOAD_MB", 25),
    )
    over = {}
    for k, raw in _read_overrides(base.db_path).items():
        kind = OVERRIDABLE.get(k)
        if kind is None:
            continue
        v = _cast(kind, raw)
        if v is not None:
            over[k] = v
    return replace(base, **over) if over else base


def save_settings(values: dict) -> None:
    """Persist UI-editable settings into the database (meta table, keys prefixed 'cfg.')."""
    s = settings()
    s.data_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(s.db_path, timeout=30)
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")
        for k, v in values.items():
            if k not in OVERRIDABLE:
                raise KeyError(f"'{k}' cannot be changed from the UI")
            raw = ("1" if v else "0") if isinstance(v, bool) else str(v)
            conn.execute("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (f"cfg.{k}", raw))
        conn.commit()
    finally:
        conn.close()
    invalidate_settings_cache()
