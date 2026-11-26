"""Synthetic load benchmark for J.A.R.V.I.S. hot paths.

Run:  python bench/bench_jarvis.py [--memories 500] [--tasks 400]
"""

from __future__ import annotations

import argparse
import json
import os
import random
import statistics
import sys
import tempfile
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from app.db import Database, encode_vector, utc_now  # noqa: E402
from app.services import memory as memory_mod  # noqa: E402
from app.services.briefing import build_daily_briefing  # noqa: E402
from app.services.memory import MemoryService, fallback_embed  # noqa: E402

WORDS = (
    "sqlite fts5 vector embedding numpy jarvis ollama model latency token context "
    "project task deadline review deploy tamil corpus keyboard android rust python "
    "briefing habit streak memory vault sandhi transliteration unicode font ascii"
).split()

WORDS_LIST = WORDS


def make_text(rng: random.Random) -> str:
    return " ".join(rng.choice(WORDS_LIST) for _ in range(rng.randint(8, 24)))


def seeded_db(path: Path, memories: int, tasks: int, dim: int, rng: random.Random) -> Database:
    np_rng = np.random.default_rng(1234)
    db = Database(path)
    db.seed_defaults({"ollama_model": "qwen2.5:7b", "ollama_base_url": "http://localhost:11434",
                      "ollama_embed_model": "nomic-embed-text", "workspace_root": str(ROOT)})
    now = utc_now()
    with db.connect() as conn:
        for i in range(memories):
            vec = np_rng.normal(size=dim).astype(np.float32)
            vec /= float(np.linalg.norm(vec))
            conn.execute(
                "INSERT INTO memories (project_id, kind, content, tags_json, embedding, embedding_dim, created_at)"
                " VALUES (?,?,?,?,?,?,?)",
                (1 if i % 3 else None, rng.choice(["fact", "decision", "note"]), make_text(rng),
                 json.dumps(["bench"]), encode_vector(vec), dim, now),
            )
        for i in range(tasks):
            conn.execute(
                "INSERT INTO tasks (project_id, title, description, status, priority, due_at, estimated_mins,"
                " tags_json, created_at, updated_at) VALUES (?,?,?,'todo',?,?,?,?,?,?)",
                (1 if i % 4 else None, make_text(rng)[:80], "bench", rng.choice(["low", "medium", "high", "urgent"]),
                 None if i % 5 else now[:10], 30, "[]", now, now),
            )
    return db


def timeit(fn, repeat: int = 25) -> tuple[float, float]:
    samples = []
    for _ in range(repeat):
        t0 = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t0) * 1000.0)
    return statistics.median(samples), min(samples)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--memories", type=int, default=500)
    ap.add_argument("--tasks", type=int, default=400)
    ap.add_argument("--dim", type=int, default=768)
    args = ap.parse_args()

    rng = random.Random(1234)
    tmp = tempfile.TemporaryDirectory()
    db_path = Path(tmp.name) / "bench.db"

    t0 = time.perf_counter()
    db = seeded_db(db_path, args.memories, args.tasks, args.dim, rng)
    seed_ms = (time.perf_counter() - t0) * 1000

    # Keep embeddings local/deterministic so we measure Python+SQL, not Ollama jitter.
    def fake_embed(text: str, url: str, model: str):
        return fallback_embed(text, dim=args.dim), "bench"

    memory_mod.embed_text_sync = fake_embed

    svc = MemoryService(db)
    query = "sqlite fts5 vector memory latency"

    rows: list[tuple[str, float, float]] = []

    med, best = timeit(lambda: svc.search(query, limit=6), repeat=25)
    rows.append(("memory_service.search (hybrid)", med, best))

    med, best = timeit(lambda: svc.list_recent(limit=40), repeat=25)
    rows.append(("memory_service.list_recent", med, best))

    med, best = timeit(lambda: build_daily_briefing(db), repeat=15)
    rows.append(("build_daily_briefing", med, best))

    med, best = timeit(lambda: db.get_settings_map(), repeat=50)
    rows.append(("db.get_settings_map", med, best))

    from app.llm import JarvisAgent
    from app.tools import ToolExecutor

    agent = JarvisAgent(db, svc, ToolExecutor(db, svc))

    def chat_context():
        agent._build_context(query, 1)

    med, best = timeit(chat_context, repeat=10)
    rows.append(("agent._build_context (per chat turn)", med, best))

    print(f"seed: {args.memories} memories x{args.dim}d, {args.tasks} tasks  ({seed_ms:.0f} ms)")
    print(f"{'operation':38} {'median ms':>10} {'best ms':>10}")
    print("-" * 61)
    for name, med, best in rows:
        print(f"{name:38} {med:10.2f} {best:10.2f}")
    total = sum(r[1] for r in rows)
    print("-" * 61)
    print(f"{'SUM (median)':38} {total:10.2f}")

    tmp.cleanup()


if __name__ == "__main__":
    main()
