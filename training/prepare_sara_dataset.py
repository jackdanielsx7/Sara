"""Build a clean ChatML JSONL training dataset for SARA AGENT (tool calling + voice communication)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.llm import DEFAULT_PERSONA
from app.tools import OLLAMA_TOOLS_SCHEMA

OUT_DIR = Path(__file__).resolve().parent / "data"


def _make_sample(user_text: str, assistant_text: str, tool_call: dict[str, Any] | None = None, tool_result: Any = None) -> dict[str, Any]:
    tools_desc = json.dumps([t["function"]["name"] for t in OLLAMA_TOOLS_SCHEMA])
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": f"{DEFAULT_PERSONA}\nAvailable tools: {tools_desc}"},
        {"role": "user", "content": user_text},
    ]
    if tool_call is not None:
        messages.append(
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [{"type": "function", "function": tool_call}],
            }
        )
        messages.append(
            {
                "role": "tool",
                "content": json.dumps(tool_result if tool_result is not None else {"ok": True}),
            }
        )
    messages.append({"role": "assistant", "content": assistant_text})
    return {"messages": messages}


CORE_SARA_EXAMPLES: list[dict[str, Any]] = [
    _make_sample(
        "Add a high priority task to finish the security audit",
        "Done, sir. I've added the high-priority task 'Finish the security audit'.",
        {"name": "create_task", "arguments": {"title": "Finish the security audit", "priority": "high"}},
        {"id": 12, "title": "Finish the security audit", "status": "todo"},
    ),
    _make_sample(
        "Remind me to call Alex tomorrow at 5pm",
        "Reminder set for tomorrow at 5:00 PM IST to call Alex, and synced to your Google Calendar.",
        {"name": "create_reminder", "arguments": {"title": "Call Alex", "remind_at": "tomorrow 5pm"}},
        {"id": 4, "title": "Call Alex", "remind_at": "2026-11-30T17:00:00+05:30"},
    ),
    _make_sample(
        "What tasks are still open?",
        "You have two open tasks: #12 Finish the security audit (high) and #14 Review Gmail setup (medium).",
        {"name": "list_tasks", "arguments": {"status": "todo"}},
        [{"id": 12, "title": "Finish the security audit", "priority": "high"}, {"id": 14, "title": "Review Gmail setup", "priority": "medium"}],
    ),
    _make_sample(
        "Mark task 12 as done",
        "Task #12 has been marked completed.",
        {"name": "update_task_status", "arguments": {"task_id": 12, "status": "done"}},
        {"id": 12, "status": "done"},
    ),
    _make_sample(
        "Check my recent emails",
        "Your latest unread message is from GitHub regarding repository security alerts.",
        {"name": "list_emails", "arguments": {"limit": 5}},
        [{"from": "noreply@github.com", "subject": "Security alert summary"}],
    ),
    _make_sample(
        "Create a new project called Voice Hub with high priority",
        "Created project 'Voice Hub' (#5) with high priority.",
        {"name": "create_project", "arguments": {"name": "Voice Hub", "priority": "high"}},
        {"id": 5, "name": "Voice Hub", "status": "active"},
    ),
    _make_sample(
        "Remember that I prefer concise spoken replies under three sentences",
        "Noted, sir. I've stored your preference for concise spoken replies.",
        {"name": "save_memory", "arguments": {"content": "User prefers concise spoken replies under three sentences.", "kind": "fact"}},
        {"id": 8, "kind": "fact"},
    ),
    _make_sample(
        "What do you remember about my reply preferences?",
        "You prefer concise, spoken-friendly replies under three sentences.",
        {"name": "search_memory", "arguments": {"query": "reply preferences"}},
        [{"kind": "fact", "content": "User prefers concise spoken replies under three sentences."}],
    ),
    _make_sample(
        "Delete task 9",
        "I've queued deletion of task #9 for your approval in the Command Center.",
        {"name": "delete_task", "arguments": {"task_id": 9}},
        {"requires_approval": True, "proposal_id": 3, "message": "Action queued for your approval (#3): Permanently delete task #9"},
    ),
    _make_sample(
        "Good evening Sara, how are systems looking?",
        "Good evening, sir. All local systems and voice services are online and ready for your command.",
    ),
]


def build_dataset(output_path: Path, with_hf: bool = False, hf_limit: int = 1200) -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []

    # Repeat core SARA AGENT tool-calling & voice examples so small-batch LoRA learns schemas reliably
    for _ in range(25):
        rows.extend(CORE_SARA_EXAMPLES)

    if with_hf:
        try:
            from datasets import load_dataset

            print(f"Downloading up to {hf_limit} rows from teknium/OpenHermes-2.5 ...")
            ds = load_dataset("teknium/OpenHermes-2.5", split=f"train[:{hf_limit}]")
            for item in ds:
                convs = item.get("conversations") or []
                msgs = []
                for turn in convs:
                    role = "user" if turn.get("from") == "human" else ("assistant" if turn.get("from") == "gpt" else "system")
                    val = (turn.get("value") or "").strip()
                    if val:
                        msgs.append({"role": role, "content": val})
                if len(msgs) >= 2:
                    rows.append({"messages": msgs})
        except Exception as exc:
            print(f"Skipping Hugging Face blend ({exc}); using offline SARA dataset.")

    with output_path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare SARA AGENT QLoRA training dataset")
    parser.add_argument("--out", type=Path, default=OUT_DIR / "sara_train.jsonl")
    parser.add_argument("--with-hf", action="store_true", help="Also blend OpenHermes-2.5 from Hugging Face")
    parser.add_argument("--hf-limit", type=int, default=1200)
    args = parser.parse_args()

    count = build_dataset(args.out, with_hf=args.with_hf, hf_limit=args.hf_limit)
    print(f"Wrote {count} training conversations to {args.out}")


if __name__ == "__main__":
    main()
