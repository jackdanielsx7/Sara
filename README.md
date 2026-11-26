# J.A.R.V.I.S. — Local-First AI Assistant

A full-stack personal AI command center for managing projects, daily tasks, habits, and long-term semantic memory using a **medium local AI model** via Ollama.

## Architecture & Tech Stack
- **Backend:** Python 3.12 + FastAPI + Uvicorn + Pydantic + `psutil`
- **Database:** SQLite (`data/jarvis.db`) with WAL mode, **FTS5 full-text search**, and **`numpy` vector similarity**
- **Local AI Engine:** Ollama (`qwen2.5:7b`, `qwen2.5:14b`, `llama3.1:8b`, or `mistral-nemo:12b`) + `nomic-embed-text` embeddings + built-in **Local Fallback Engine** when Ollama is offline
- **Frontend:** Self-contained dark HUD Command Center SPA (`static/`) served directly by FastAPI

## Quick Start

1. **(Optional, recommended) Pull your medium local model in Ollama:**
   ```powershell
   ollama pull qwen2.5:7b
   ollama pull nomic-embed-text
   ```
2. **Start J.A.R.V.I.S.:**
   ```powershell
   .\start_jarvis.ps1
   ```
   Or manually:
   ```powershell
   python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
   ```
3. Open **http://127.0.0.1:8000** in your browser.

## Running Tests
```powershell
python -m unittest discover -s tests -v
```

## Performance Notes

Hot paths are measured with a synthetic-data benchmark (embeddings are stubbed so it
measures Python + SQLite, not Ollama jitter):

```powershell
python bench/bench_jarvis.py                      # 500 memories / 400 tasks
python bench/bench_jarvis.py --memories 5000 --tasks 2000
```

| Operation | Before | After |
|---|---|---|
| `memory_service.search` (5k memories) | 4.6 ms *but only searched the 200 most recent* | 3.0 ms, searches the whole vault |
| `agent._build_context` per chat turn (5k memories) | 49 ms (cold path) | 5.1 ms |
| `GET /api/health` | 24.8 ms | 3.2 ms |
| `GET /api/settings` | 23.1 ms | 1.1 ms |
| chat turn with a warm model | 1.3 s → several s after idle | 0.4–3.5 s, stays resident |

What changed:
- **One pooled keep-alive HTTP client** instead of a new `httpx.Client` per Ollama call
  (the tool loop used to pay a TCP handshake up to 4x per turn).
- **`keep_alive=30m` + `num_ctx=4096`** on every chat so the 4.4 GB model stops
  unloading after 5 minutes and has a smaller, faster KV cache.
- **Background prewarm at startup** loads the chat + embedding models before the
  first prompt.
- **Cached decoded vector index** for memory search; invalidated on insert/delete.
  `COUNT(*)` was replaced with an O(1) `MAX(id)` probe because counting rows on a
  BLOB-heavy table costs ~11 ms at 5k memories.
- **Vectorised scoring** (one `matmul` + `argpartition`) instead of a per-row Python
  loop, and only the top-K rows get hydrated into dicts.
- **Settings map cached** with invalidation on write (it was re-read from SQLite
  several times per chat turn).
- **10 s TTL cache on Ollama `/api/tags`** — the health route is polled every 15 s and
  each probe cost ~21 ms of Ollama disk I/O.
- **GZip** on the SPA + JSON responses.
- Briefing project progress is a single SQL aggregate instead of O(projects x tasks).

### Tuning knobs (see `.env.example`)

| Variable | Default | Effect |
|---|---|---|
| `OLLAMA_KEEP_ALIVE` | `30m` | How long the model stays loaded between prompts |
| `OLLAMA_NUM_CTX` | `4096` | KV cache size; smaller = faster prefill |
| `OLLAMA_EMBED_TIMEOUT_SECONDS` | `10` | Embedding timeout before the local n-gram fallback |
| `JARVIS_PREWARM` | `1` | Load models in the background at startup |
| `JARVIS_MEMORY_VECTOR_LIMIT` | `20000` | Max memories scanned for vector recall |

> `pip list --outdated` reports `httpx 0.28.1 -> 0.29.0`, but **Starlette 1.10 caps
> `httpx<0.29.0`** (its `full` extra) and `TestClient` is built on httpx, so it is
> pinned deliberately. Every other J.A.R.V.I.S. dependency is at its latest
> compatible release.
