"""Centralized configuration for the EBS-LLM pipeline.

All tunable parameters are here — calibrate from real data (see SPEC §10).
"""

from pydantic import BaseModel


class Config(BaseModel):
    """Pipeline configuration with all tunable parameters.

    All values can be overridden by subclassing or by passing keyword arguments.
    See SPEC §10 for calibration guidance.
    """

    # ── Scoring ───────────────────────────────────────────────────────────────
    # Weight of novelty vs interest in the final score (α > 0.5 = novelty-first)
    alpha: float = 0.65
    # Minimum interest score below which novelty is NOT computed (cost optimisation)
    interest_threshold: float = 0.3

    # ── Knowledge Base ────────────────────────────────────────────────────────
    # Days of inactivity after which a (disease, location) arc is considered expired
    kb_expiry_days: int = 180  # 6 months

    # ── LLM ──────────────────────────────────────────────────────────────────
    ollama_host: str = "http://localhost:11434"
    # qwen2.5:3b is used for both tasks: fast, no thinking mode, structured-output friendly.
    # Switch to a larger model (e.g. qwen3.5:9b) only via the native Ollama API
    # with think=false, as the OpenAI-compatible endpoint cannot disable thinking.
    relevance_model: str = "qwen2.5:3b"
    extraction_model: str = "qwen2.5:3b"

    # ── FSD (First Story Detection) ───────────────────────────────────────────
    # Cosine similarity threshold above which an article is flagged as a duplicate
    fsd_threshold: float = 0.85
    # Novelty score assigned to a confirmed duplicate (provisional — SPEC §10)
    fsd_duplicate_score: float = 0.05
    # Path to the persisted FAISS index (created automatically on first run);
    # the article ids are stored alongside it as <path>.ids.json
    fsd_index_path: str = "data/fsd.index"

    # ── Database ──────────────────────────────────────────────────────────────
    db_path: str = "data/ebs.db"

    # ── Queue ─────────────────────────────────────────────────────────────────
    queue_poll_interval_seconds: float = 5.0
    # How long a dequeued item stays locked before rescue_stale() requeues it.
    # Must comfortably exceed the slowest stage (two LLM calls for extraction).
    queue_lock_window_minutes: int = 10


# Singleton — import this everywhere
config = Config()
