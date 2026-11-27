from __future__ import annotations

import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from agent.config import get_settings
from agent.goal.store import deserialize_goal, serialize_goal
from agent.memory import AgentEvent, PendingInteraction, TaskMemory, is_internal_user_message, is_placeholder_title
from agent.ingest.inbox import Attachment
from agent.reasoning.plan import PlanNode


def _serialize_plan(
    nodes: list[PlanNode],
    reasoning: str,
    *,
    total_steps: int = 0,
    deferred: bool = False,
    plan_mode_turn: bool = False,
) -> str | None:
    if not nodes and not deferred:
        return None
    payload: dict[str, Any] = {
        "reasoning": reasoning,
        "nodes": [n.to_dict() for n in nodes],
    }
    if total_steps > 0:
        payload["total_steps"] = total_steps
    if deferred:
        payload["deferred"] = True
        payload["plan_mode_turn"] = plan_mode_turn
    return json.dumps(payload, ensure_ascii=False)


def _deserialize_plan(data: str | None) -> tuple[list[PlanNode], str, int, bool, bool]:
    if not data:
        return [], "", 0, False, False
    payload = json.loads(data)
    if not isinstance(payload, dict):
        return [], "", 0, False, False
    nodes = [
        PlanNode.from_dict(item)
        for item in payload.get("nodes", [])
        if isinstance(item, dict)
    ]
    total = int(payload.get("total_steps", 0) or 0)
    deferred = bool(payload.get("deferred"))
    plan_mode_turn = bool(payload.get("plan_mode_turn"))
    return nodes, str(payload.get("reasoning", "")), total, deferred, plan_mode_turn


def _migrate_schema(conn: sqlite3.Connection) -> None:
    columns = {row[1] for row in conn.execute("PRAGMA table_info(session_meta)")}
    if "pending_json" not in columns:
        conn.execute("ALTER TABLE session_meta ADD COLUMN pending_json TEXT")
    if "resume_step" not in columns:
        conn.execute("ALTER TABLE session_meta ADD COLUMN resume_step INTEGER NOT NULL DEFAULT 1")
    if "loaded_skills_json" not in columns:
        conn.execute("ALTER TABLE session_meta ADD COLUMN loaded_skills_json TEXT NOT NULL DEFAULT '[]'")
    if "goal_json" not in columns:
        conn.execute("ALTER TABLE session_meta ADD COLUMN goal_json TEXT")
    if "attachments_json" not in columns:
        conn.execute(
            "ALTER TABLE session_meta ADD COLUMN attachments_json TEXT NOT NULL DEFAULT '[]'"
        )
    if "plan_json" not in columns:
        conn.execute("ALTER TABLE session_meta ADD COLUMN plan_json TEXT")
    if "paor_json" not in columns:
        conn.execute("ALTER TABLE session_meta ADD COLUMN paor_json TEXT")
    if "prompt_profile" not in columns:
        conn.execute("ALTER TABLE session_meta ADD COLUMN prompt_profile TEXT")
    if "output_format" not in columns:
        conn.execute("ALTER TABLE session_meta ADD COLUMN output_format TEXT")
    if "trusted_tools_json" not in columns:
        conn.execute(
            "ALTER TABLE session_meta ADD COLUMN trusted_tools_json TEXT NOT NULL DEFAULT '[]'"
        )
    if "trust_non_whitelist_commands" not in columns:
        conn.execute(
            "ALTER TABLE session_meta ADD COLUMN trust_non_whitelist_commands INTEGER NOT NULL DEFAULT 0"
        )

    # One-off repair for databases written before PRAGMA foreign_keys was enabled:
    # those can hold messages/events/session_meta rows whose parent session is gone,
    # which then makes re-registering the same session id fail on the session_meta
    # primary key. Guarded by user_version so it never runs on the hot path again.
    version = int(conn.execute("PRAGMA user_version").fetchone()[0] or 0)
    if version < 1:
        for table in ("messages", "events", "session_meta"):
            conn.execute(
                f"DELETE FROM {table} WHERE session_id NOT IN (SELECT id FROM sessions)"
            )
        conn.execute("PRAGMA user_version = 1")


def _serialize_paor(memory: TaskMemory) -> str:
    return json.dumps(
        {
            "last_observation": memory.last_observation,
            "last_reflection": memory.last_reflection,
            "loop_phase": memory.loop_phase,
            "replan_count": memory.replan_count,
            "last_full_replan_step": memory.last_full_replan_step,
        },
        ensure_ascii=False,
    )


def _deserialize_paor(data: str | None, mem: TaskMemory) -> None:
    if not data:
        return
    try:
        payload = json.loads(data)
    except json.JSONDecodeError:
        return
    if not isinstance(payload, dict):
        return
    mem.last_observation = str(payload.get("last_observation", "") or "")
    mem.last_reflection = str(payload.get("last_reflection", "") or "")
    mem.loop_phase = str(payload.get("loop_phase", "act") or "act")
    mem.replan_count = int(payload.get("replan_count", 0) or 0)
    mem.last_full_replan_step = int(payload.get("last_full_replan_step", 0) or 0)


def _serialize_attachments(attachments: list[Attachment]) -> str:
    return json.dumps([a.to_dict() for a in attachments], ensure_ascii=False)


def _deserialize_attachments(data: str | None) -> list[Attachment]:
    if not data:
        return []
    payload = json.loads(data)
    if not isinstance(payload, list):
        return []
    return [Attachment.from_dict(item) for item in payload if isinstance(item, dict)]


def _serialize_trusted_tools(tools: set[str]) -> str:
    return json.dumps(sorted(tools), ensure_ascii=False)


def _deserialize_trusted_tools(data: str | None) -> set[str]:
    if not data:
        return set()
    try:
        payload = json.loads(data)
    except json.JSONDecodeError:
        return set()
    if not isinstance(payload, list):
        return set()
    return {str(item) for item in payload if str(item).strip()}


def _serialize_pending(pending: PendingInteraction | None) -> str | None:
    if pending is None:
        return None
    return json.dumps(
        {
            "kind": pending.kind,
            "tool_call": pending.tool_call,
            "step": pending.step,
            "assistant_content": pending.assistant_content,
            "remaining_calls": pending.remaining_calls,
            "approved": pending.approved,
            "answer": pending.answer,
        },
        ensure_ascii=False,
    )


def _deserialize_pending(data: str | None) -> PendingInteraction | None:
    if not data:
        return None
    payload = json.loads(data)
    return PendingInteraction(
        kind=payload["kind"],
        tool_call=payload["tool_call"],
        step=payload["step"],
        assistant_content=payload.get("assistant_content"),
        remaining_calls=payload.get("remaining_calls", []),
        approved=payload.get("approved"),
        answer=payload.get("answer"),
    )


def _db_path() -> Path:
    settings = get_settings()
    path = settings.resolve_workspace() / ".agent" / "sessions.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def sessions_db_path() -> Path:
    return _db_path()


@contextmanager
def _db() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(_db_path())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    # The schema declares ON DELETE CASCADE on messages/events/session_meta, but
    # SQLite only enforces it when this pragma is on for the connection. Without
    # it, deleting a session left orphan child rows behind.
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with _db() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                idx INTEGER NOT NULL,
                payload TEXT NOT NULL,
                FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                idx INTEGER NOT NULL,
                type TEXT NOT NULL,
                content TEXT NOT NULL,
                metadata TEXT NOT NULL,
                FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS session_meta (
                session_id TEXT PRIMARY KEY,
                subtasks TEXT NOT NULL DEFAULT '[]',
                tool_failures TEXT NOT NULL DEFAULT '{}',
                FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE
            );
            -- Hot paths: loading a session replays messages/events ordered by idx,
            -- and the session list is sorted by updated_at DESC. Without indexes
            -- these become full scans once the history grows.
            CREATE INDEX IF NOT EXISTS idx_messages_session_idx
                ON messages(session_id, idx);
            CREATE INDEX IF NOT EXISTS idx_events_session_idx
                ON events(session_id, idx);
            CREATE INDEX IF NOT EXISTS idx_sessions_updated_at
                ON sessions(updated_at DESC);
            """
        )
        _migrate_schema(conn)


def create_session(title: str = "New task") -> str:
    init_db()
    session_id = new_session_id()
    now = time.time()
    with _db() as conn:
        conn.execute(
            "INSERT INTO sessions (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (session_id, title, now, now),
        )
        conn.execute(
            "INSERT INTO session_meta (session_id, subtasks, tool_failures) VALUES (?, '[]', '{}')",
            (session_id,),
        )
    return session_id


def new_session_id() -> str:
    return uuid.uuid4().hex[:12]


def session_has_content(memory: TaskMemory) -> bool:
    if memory.pending is not None:
        return True
    for msg in memory.messages:
        if msg.get("role") == "user" and str(msg.get("content", "")).strip():
            return True
    if memory.events:
        return True
    if memory.attachments:
        return True
    return False


def _session_row_has_content(conn: sqlite3.Connection, session_id: str) -> bool:
    if conn.execute(
        "SELECT 1 FROM messages WHERE session_id = ? LIMIT 1", (session_id,)
    ).fetchone():
        return True
    if conn.execute(
        "SELECT 1 FROM events WHERE session_id = ? LIMIT 1", (session_id,)
    ).fetchone():
        return True
    row = conn.execute(
        "SELECT attachments_json FROM session_meta WHERE session_id = ?",
        (session_id,),
    ).fetchone()
    if row is not None:
        raw = row["attachments_json"]
        if raw and raw not in ("", "[]"):
            try:
                attachments = json.loads(raw)
            except json.JSONDecodeError:
                attachments = []
            if attachments:
                return True
    return False


def _purge_session_rows(conn: sqlite3.Connection, session_id: str) -> None:
    """Delete a session together with every child row it owns.

    Cascades handle this on databases created with ``PRAGMA foreign_keys=ON``,
    but we delete explicitly anyway so behaviour is identical on legacy files.
    """
    for table in ("messages", "events", "session_meta"):
        conn.execute(f"DELETE FROM {table} WHERE session_id = ?", (session_id,))
    conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))


def purge_empty_sessions(*, grace_seconds: float = 86400.0) -> int:
    init_db()
    removed = 0
    now = time.time()
    with _db() as conn:
        rows = conn.execute("SELECT id, updated_at FROM sessions").fetchall()
        for row in rows:
            session_id = str(row["id"])
            updated_at = float(row["updated_at"] or 0)
            # Keep empty drafts briefly so Desktop can reopen them after refresh.
            if now - updated_at < grace_seconds:
                continue
            if _session_row_has_content(conn, session_id):
                continue
            _purge_session_rows(conn, session_id)
            removed += 1
    return removed


def register_draft_session(session_id: str, title: str = "新建任务") -> None:
    """Persist an empty session shell so draft ids survive refresh."""
    init_db()
    now = time.time()
    with _db() as conn:
        existing = conn.execute(
            "SELECT id FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
        if existing:
            conn.execute(
                "UPDATE sessions SET title = ?, updated_at = ? WHERE id = ?",
                (title, now, session_id),
            )
            return
        conn.execute(
            "INSERT INTO sessions (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (session_id, title, now, now),
        )
        conn.execute(
            "INSERT OR IGNORE INTO session_meta (session_id, subtasks, tool_failures) VALUES (?, '[]', '{}')",
            (session_id,),
        )


def list_sessions() -> list[dict[str, Any]]:
    init_db()
    purge_empty_sessions()
    with _db() as conn:
        rows = conn.execute(
            """
            SELECT s.id, s.title, s.created_at, s.updated_at
            FROM sessions s
            WHERE EXISTS (SELECT 1 FROM messages m WHERE m.session_id = s.id)
               OR EXISTS (SELECT 1 FROM events e WHERE e.session_id = s.id)
               OR EXISTS (
                    SELECT 1 FROM session_meta sm
                    WHERE sm.session_id = s.id
                      AND sm.attachments_json IS NOT NULL
                      AND sm.attachments_json NOT IN ('', '[]')
               )
            ORDER BY s.updated_at DESC
            """
        ).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            if is_placeholder_title(str(item.get("title") or "")):
                derived = _derive_title_from_messages(conn, str(item["id"]))
                if derived:
                    item["title"] = derived
                    conn.execute(
                        "UPDATE sessions SET title = ? WHERE id = ?",
                        (derived, item["id"]),
                    )
            result.append(item)
    return result


def _snippet_from_payload(payload: str | None, query: str, *, radius: int = 60) -> str:
    """Best-effort context window around a match inside a stored message."""
    if not payload:
        return ""
    try:
        data = json.loads(payload)
    except json.JSONDecodeError:
        return ""
    if not isinstance(data, dict):
        return ""
    content = str(data.get("content") or "").strip()
    if not content:
        return ""
    index = content.lower().find(query.lower())
    if index < 0:
        return content[: radius * 2].strip()
    start = max(0, index - radius)
    end = min(len(content), index + len(query) + radius)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(content) else ""
    return f"{prefix}{content[start:end].strip()}{suffix}"


def search_sessions(query: str, *, limit: int = 20) -> list[dict[str, Any]]:
    """Search session titles and message content.

    A LIKE scan is enough here: the session table stays small, and this keeps
    search working without an FTS index to migrate and maintain. The ``idx``
    indexes from ``init_db`` keep each session's message lookup cheap.
    """
    text = (query or "").strip()
    if not text:
        return []
    init_db()
    pattern = f"%{text}%"
    capped = max(1, min(int(limit or 20), 100))
    with _db() as conn:
        rows = conn.execute(
            """
            SELECT s.id, s.title, s.updated_at,
                   (SELECT m.payload FROM messages m
                     WHERE m.session_id = s.id AND m.payload LIKE ?
                     ORDER BY m.idx LIMIT 1) AS hit
            FROM sessions s
            WHERE s.title LIKE ?
               OR EXISTS (
                    SELECT 1 FROM messages m2
                    WHERE m2.session_id = s.id AND m2.payload LIKE ?
               )
            ORDER BY s.updated_at DESC
            LIMIT ?
            """,
            (pattern, pattern, pattern, capped),
        ).fetchall()

    results: list[dict[str, Any]] = []
    for row in rows:
        item: dict[str, Any] = {
            "id": row["id"],
            "title": row["title"],
            "updated_at": row["updated_at"],
        }
        snippet = _snippet_from_payload(row["hit"], text)
        if snippet:
            item["snippet"] = snippet
        results.append(item)
    return results


def _derive_title_from_messages(conn: sqlite3.Connection, session_id: str) -> str | None:
    from agent.memory import title_from_user_text

    for row in conn.execute(
        "SELECT payload FROM messages WHERE session_id = ? ORDER BY idx",
        (session_id,),
    ):
        try:
            payload = json.loads(row["payload"])
        except json.JSONDecodeError:
            continue
        if not isinstance(payload, dict) or payload.get("role") != "user":
            continue
        return title_from_user_text(str(payload.get("content", "") or ""))
    return None


def resolve_session_id(prefix: str) -> str:
    matches = [row["id"] for row in list_sessions() if str(row["id"]).startswith(prefix)]
    if not matches:
        raise ValueError(f"Session not found: {prefix}")
    if len(matches) > 1:
        raise ValueError(f"Ambiguous session id prefix: {prefix}")
    return matches[0]


def delete_session(session_id: str) -> None:
    init_db()
    with _db() as conn:
        _purge_session_rows(conn, session_id)


def update_session_title(session_id: str, title: str) -> None:
    clean = title.strip()[:80]
    if not clean:
        raise ValueError("title is required")
    init_db()
    now = time.time()
    with _db() as conn:
        cur = conn.execute(
            "UPDATE sessions SET title = ?, updated_at = ? WHERE id = ?",
            (clean, now, session_id),
        )
        if cur.rowcount == 0:
            raise ValueError(f"Session not found: {session_id}")
    try:
        from agent.desktop.chat import get_runtime

        runtime = get_runtime(session_id)
        if runtime is not None:
            runtime.memory.title = clean
    except ImportError:
        pass


def load_session(session_id: str) -> TaskMemory | None:
    init_db()
    with _db() as conn:
        row = conn.execute(
            "SELECT id, title FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
        if row is None:
            return None

        messages = [
            json.loads(r["payload"])
            for r in conn.execute(
                "SELECT payload FROM messages WHERE session_id = ? ORDER BY idx",
                (session_id,),
            )
        ]
        from agent.context import repair_tool_call_messages

        messages = repair_tool_call_messages(messages)
        events = [
            AgentEvent(
                type=r["type"],
                content=r["content"],
                metadata=json.loads(r["metadata"]),
            )
            for r in conn.execute(
                "SELECT type, content, metadata FROM events WHERE session_id = ? ORDER BY idx",
                (session_id,),
            )
        ]
        meta = conn.execute(
            "SELECT subtasks, tool_failures, pending_json, resume_step, loaded_skills_json, goal_json, attachments_json, plan_json, paor_json, prompt_profile, output_format, trusted_tools_json, trust_non_whitelist_commands FROM session_meta WHERE session_id = ?",
            (session_id,),
        ).fetchone()

    mem = TaskMemory(
        messages=messages,
        events=events,
        session_id=session_id,
        title=row["title"],
    )
    mem.saved_message_count = len(messages)
    mem.saved_event_count = len(events)
    stored_title = row["title"]
    if is_placeholder_title(mem.title):
        for message in messages:
            if message.get("role") == "user":
                mem.maybe_update_title_from_user(str(message.get("content", "")))
                break
    if (
        mem.title
        and mem.title != stored_title
        and not is_placeholder_title(mem.title)
    ):
        with _db() as conn:
            conn.execute(
                "UPDATE sessions SET title = ? WHERE id = ?",
                (mem.title, session_id),
            )
    if meta:
        mem.subtasks = json.loads(meta["subtasks"])
        mem.tool_failures = json.loads(meta["tool_failures"])
        mem.pending = _deserialize_pending(meta["pending_json"])
        mem.resume_step = int(meta["resume_step"] or 1)
        mem.loaded_skills = json.loads(meta["loaded_skills_json"] or "[]")
        mem.session_goal = deserialize_goal(meta["goal_json"])
        raw_attachments = meta["attachments_json"] if "attachments_json" in meta.keys() else "[]"
        mem.attachments = _deserialize_attachments(raw_attachments)
        raw_plan = meta["plan_json"] if "plan_json" in meta.keys() else None
        mem.plan_nodes, mem.plan_reasoning, plan_total, plan_deferred, plan_mode_turn = _deserialize_plan(
            raw_plan
        )
        mem.plan_deferred = plan_deferred
        mem.plan_mode_turn = plan_mode_turn
        if plan_total > 0:
            mem.plan_total_steps = plan_total
        elif mem.plan_nodes:
            mem.plan_total_steps = len(mem.plan_nodes)
        elif mem.subtasks and not mem.plan_total_steps:
            mem.plan_total_steps = len(mem.subtasks)
        raw_paor = meta["paor_json"] if "paor_json" in meta.keys() else None
        _deserialize_paor(raw_paor, mem)
        raw_profile = meta["prompt_profile"] if "prompt_profile" in meta.keys() else None
        if raw_profile:
            mem.prompt_profile = str(raw_profile)
        raw_format = meta["output_format"] if "output_format" in meta.keys() else None
        if raw_format:
            mem.output_format = str(raw_format)
        raw_trusted = meta["trusted_tools_json"] if "trusted_tools_json" in meta.keys() else "[]"
        mem.trusted_tools = _deserialize_trusted_tools(raw_trusted)
        if "trust_non_whitelist_commands" in meta.keys():
            mem.trust_non_whitelist_commands = bool(meta["trust_non_whitelist_commands"])
    return mem


def _strip_ephemeral_client_context(memory: TaskMemory) -> None:
    if not memory.messages or memory.messages[0].get("role") != "system":
        return
    from agent.prompts.client_context import format_client_context_block

    block = format_client_context_block(memory.client_context)
    if not block:
        return
    content = str(memory.messages[0].get("content", ""))
    needle = f"\n{block}\n"
    if needle in content:
        memory.messages[0]["content"] = content.replace(needle, "\n", 1)


def save_session(memory: TaskMemory, *, force: bool = False) -> None:
    _strip_ephemeral_client_context(memory)
    if not session_has_content(memory):
        if memory.session_id:
            init_db()
            with _db() as conn:
                if not _session_row_has_content(conn, memory.session_id):
                    _purge_session_rows(conn, memory.session_id)
        return

    if not memory.session_id:
        memory.session_id = new_session_id()

    init_db()
    session_id = memory.session_id
    now = time.time()
    title = memory.title or "新建任务"

    with _db() as conn:
        existing = conn.execute(
            "SELECT id FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
        if existing:
            conn.execute(
                "UPDATE sessions SET title = ?, updated_at = ? WHERE id = ?",
                (title, now, session_id),
            )
        else:
            conn.execute(
                "INSERT INTO sessions (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (session_id, title, now, now),
            )

        if memory.messages:
            conn.execute(
                "UPDATE messages SET payload = ? WHERE session_id = ? AND idx = 0",
                (
                    json.dumps(memory.messages[0], ensure_ascii=False),
                    session_id,
                ),
            )

        msg_start = memory.saved_message_count
        if msg_start < len(memory.messages):
            conn.executemany(
                "INSERT INTO messages (session_id, idx, payload) VALUES (?, ?, ?)",
                [
                    (session_id, i, json.dumps(msg, ensure_ascii=False))
                    for i, msg in enumerate(memory.messages[msg_start:], start=msg_start)
                ],
            )

        evt_start = memory.saved_event_count
        if evt_start < len(memory.events):
            conn.executemany(
                "INSERT INTO events (session_id, idx, type, content, metadata) VALUES (?, ?, ?, ?, ?)",
                [
                    (
                        session_id,
                        i,
                        event.type,
                        event.content,
                        json.dumps(event.metadata, ensure_ascii=False),
                    )
                    for i, event in enumerate(memory.events[evt_start:], start=evt_start)
                ],
            )

        conn.execute(
            """
            INSERT INTO session_meta (session_id, subtasks, tool_failures, pending_json, resume_step, loaded_skills_json, goal_json, attachments_json, plan_json, paor_json, prompt_profile, output_format, trusted_tools_json, trust_non_whitelist_commands)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(session_id) DO UPDATE SET
                subtasks = excluded.subtasks,
                tool_failures = excluded.tool_failures,
                pending_json = excluded.pending_json,
                resume_step = excluded.resume_step,
                loaded_skills_json = excluded.loaded_skills_json,
                goal_json = excluded.goal_json,
                attachments_json = excluded.attachments_json,
                plan_json = excluded.plan_json,
                paor_json = excluded.paor_json,
                prompt_profile = excluded.prompt_profile,
                output_format = excluded.output_format,
                trusted_tools_json = excluded.trusted_tools_json,
                trust_non_whitelist_commands = excluded.trust_non_whitelist_commands
            """,
            (
                session_id,
                json.dumps(memory.subtasks, ensure_ascii=False),
                json.dumps(memory.tool_failures, ensure_ascii=False),
                _serialize_pending(memory.pending),
                memory.resume_step,
                json.dumps(memory.loaded_skills, ensure_ascii=False),
                serialize_goal(memory.session_goal),
                _serialize_attachments(memory.attachments),
                _serialize_plan(
                    memory.plan_nodes,
                    memory.plan_reasoning,
                    total_steps=memory.plan_total_steps,
                    deferred=memory.plan_deferred,
                    plan_mode_turn=memory.plan_mode_turn,
                ),
                _serialize_paor(memory),
                memory.prompt_profile,
                memory.output_format,
                _serialize_trusted_tools(memory.trusted_tools),
                int(bool(memory.trust_non_whitelist_commands)),
            ),
        )

    memory.saved_message_count = len(memory.messages)
    memory.saved_event_count = len(memory.events)


def get_session_detail(session_id: str) -> dict[str, Any] | None:
    memory = load_session(session_id)
    if memory is None:
        return None
    return get_session_detail_from_memory(memory)


def sync_session_state(session_id: str, after: int = 0) -> dict[str, Any] | None:
    """Incremental session sync for SSE recovery (events after index `after`)."""
    try:
        from agent.desktop.chat import get_runtime
    except ImportError:
        get_runtime = None  # type: ignore[assignment,misc]

    runtime = get_runtime(session_id) if get_runtime is not None else None
    if runtime is not None:
        memory = runtime.memory
        all_events = memory.events
        tail = all_events[max(0, after) :]
        return {
            "session_id": session_id,
            "title": memory.title,
            "running": bool(runtime.running),
            "pending": _pending_public(memory.pending),
            "event_count": len(all_events),
            "events": [
                {"type": e.type, "content": e.content, "metadata": e.metadata}
                for e in tail
            ],
        }

    memory = load_session(session_id)
    if memory is None:
        return None
    all_events = memory.events
    tail = all_events[max(0, after) :]
    return {
        "session_id": session_id,
        "title": memory.title,
        "running": False,
        "pending": _pending_public(memory.pending),
        "event_count": len(all_events),
        "events": [
            {"type": e.type, "content": e.content, "metadata": e.metadata}
            for e in tail
        ],
    }


def get_session_detail_from_memory(memory: TaskMemory) -> dict[str, Any]:
    session_id = memory.session_id or ""
    turns: list[dict[str, Any]] = []
    user_messages = [m["content"] for m in memory.messages if m.get("role") == "user"]
    agent_event_groups: list[list[AgentEvent]] = []
    current_group: list[AgentEvent] = []

    for event in memory.events:
        if event.type == "final":
            current_group.append(event)
            agent_event_groups.append(current_group)
            current_group = []
        elif event.type in {"error", "step_limit", "interrupted"}:
            current_group.append(event)
            agent_event_groups.append(current_group)
            current_group = []
        else:
            current_group.append(event)

    if current_group:
        agent_event_groups.append(current_group)

    if user_messages and len(agent_event_groups) > len(user_messages):
        tail = agent_event_groups[len(user_messages) - 1 :]
        agent_event_groups = agent_event_groups[: len(user_messages) - 1]
        merged_tail: list[AgentEvent] = []
        for group in tail:
            merged_tail.extend(group)
        agent_event_groups.append(merged_tail)

    if user_messages and not agent_event_groups and memory.events:
        agent_event_groups = [[] for _ in range(max(0, len(user_messages) - 1))]
        agent_event_groups.append(list(memory.events))

    def _answer_from_group(group: list[AgentEvent]) -> str | None:
        final = next((e for e in reversed(group) if e.type == "final"), None)
        if final and final.content:
            return final.content
        thought = next(
            (e for e in reversed(group) if e.type in {"thought", "thought_delta"} and e.content),
            None,
        )
        if thought and thought.content:
            return thought.content
        return (
            next((e.content for e in reversed(group) if e.type == "error"), None)
            or next((e.content for e in reversed(group) if e.type == "step_limit"), None)
            or next((e.content for e in reversed(group) if e.type == "interrupted"), None)
        )

    def _agent_turn_from_groups(groups: list[list[AgentEvent]]) -> dict[str, Any] | None:
        merged: list[AgentEvent] = []
        for group in groups:
            merged.extend(group)
        if not merged:
            return None
        return {
            "role": "agent",
            "content": _answer_from_group(merged),
            "events": [
                {"type": e.type, "content": e.content, "metadata": e.metadata}
                for e in merged
                if e.type != "final"
            ],
        }

    accumulated_groups: list[list[AgentEvent]] = []
    visible_user_turns = 0

    def _flush_agent_turn() -> None:
        nonlocal accumulated_groups
        agent_turn = _agent_turn_from_groups(accumulated_groups)
        accumulated_groups = []
        if agent_turn is not None:
            turns.append(agent_turn)

    for i, user_text in enumerate(user_messages):
        group = agent_event_groups[i] if i < len(agent_event_groups) else None
        if is_internal_user_message(str(user_text)):
            if group:
                accumulated_groups.append(group)
            continue

        _flush_agent_turn()
        turns.append({"role": "user", "content": user_text})
        visible_user_turns += 1
        if group:
            accumulated_groups.append(group)

    _flush_agent_turn()

    return {
        "session_id": session_id,
        "title": memory.title,
        "turns": turns,
        "pending": _pending_public(memory.pending),
        "attachments": [item.to_dict() for item in memory.attachments],
        "meta": {
            "user_turns": visible_user_turns,
            "agent_groups": len(agent_event_groups),
            "event_count": len(memory.events),
        },
        "events": [
            {"type": e.type, "content": e.content, "metadata": e.metadata}
            for e in memory.events
        ],
    }


def _pending_public(pending: PendingInteraction | None) -> dict[str, Any] | None:
    if pending is None:
        return None
    tool_call = pending.tool_call or {}
    arguments = tool_call.get("arguments", {}) or {}
    warning = None
    approval_reason = None
    approval_risk = None
    approval_trust_scope = None
    tool_name = tool_call.get("name")
    if pending.kind == "approval" and tool_name:
        try:
            from agent.approval import (
                approval_context,
                approval_trust_scope as resolve_trust_scope,
                command_risk_warning,
            )

            context = approval_context(str(tool_name))
            approval_reason = context["reason"]
            approval_risk = context["risk"]
            approval_trust_scope = resolve_trust_scope(str(tool_name))
            if tool_name == "run_command":
                warning = command_risk_warning(str(arguments.get("command", "")))
        except Exception:  # noqa: BLE001 - intentional fallback
            warning = None
    if pending.kind == "skill_proposal":
        return {
            "type": "paused",
            "kind": pending.kind,
            "arguments": tool_call if isinstance(tool_call, dict) else {},
        }
    if pending.kind == "step_limit":
        arguments = tool_call if isinstance(tool_call, dict) else {}
        return {
            "type": "paused",
            "kind": pending.kind,
            "arguments": arguments,
        }
    if pending.kind == "approval" and tool_name == "spawn_subagents":
        from agent.tools.spawn_subagent import coder_tasks_from_arguments

        coder_tasks = coder_tasks_from_arguments(arguments if isinstance(arguments, dict) else {})
        if coder_tasks:
            arguments = {
                **(arguments if isinstance(arguments, dict) else {}),
                "coder_tasks": coder_tasks,
                "count": len(coder_tasks),
            }
    if pending.kind == "ask_user":
        from agent.tools.ask_user import normalize_ask_user_arguments, summarize_ask_user_arguments

        normalized = normalize_ask_user_arguments(arguments)
        if normalized:
            arguments = normalized
        return {
            "type": "paused",
            "kind": pending.kind,
            "tool": tool_name,
            "arguments": arguments,
            "question": summarize_ask_user_arguments(arguments) or None,
            "warning": warning,
        }
    return {
        "type": "paused",
        "kind": pending.kind,
        "tool": tool_name,
        "arguments": arguments if isinstance(arguments, dict) else {},
        "question": arguments.get("question") if isinstance(arguments, dict) else None,
        "warning": warning,
        "reason": approval_reason,
        "risk": approval_risk,
        "trust_scope": approval_trust_scope,
    }
