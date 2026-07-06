"""Analysis runner service — shared by the HTTP API and the CLI.

Owns: analysis lifecycle (create → run graph → persist), and the in-memory
progress event hub used by the SSE endpoint.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import date
from typing import Any, Optional

from loguru import logger

from finagent.core.state import FinAgentState, ProgressEvent
from finagent.data.storage import AnalysisStore
from finagent.workflow.graph import build_graph


class EventHub:
    """Per-analysis progress events: live queues + replayable history."""

    def __init__(self) -> None:
        self._history: dict[str, list[dict]] = {}
        self._queues: dict[str, list[asyncio.Queue]] = {}

    def emit(self, analysis_id: str, event: dict) -> None:
        self._history.setdefault(analysis_id, []).append(event)
        for queue in self._queues.get(analysis_id, []):
            queue.put_nowait(event)

    def subscribe(self, analysis_id: str) -> tuple[list[dict], asyncio.Queue]:
        queue: asyncio.Queue = asyncio.Queue()
        self._queues.setdefault(analysis_id, []).append(queue)
        return list(self._history.get(analysis_id, [])), queue

    def unsubscribe(self, analysis_id: str, queue: asyncio.Queue) -> None:
        queues = self._queues.get(analysis_id, [])
        if queue in queues:
            queues.remove(queue)

    def close(self, analysis_id: str) -> None:
        for queue in self._queues.get(analysis_id, []):
            queue.put_nowait(None)  # sentinel: stream ends


hub = EventHub()
store = AnalysisStore()


def make_initial_state(
    *, use_case: str, company_name: str, company_code: str = "",
    company_industry: str = "", documents: list[dict], user_notes: str = "",
) -> FinAgentState:
    return {
        "analysis_id": uuid.uuid4().hex[:12],
        "use_case": use_case,
        "company_name": company_name,
        "company_code": company_code or None,
        "company_industry": company_industry,
        "analysis_date": date.today().isoformat(),
        "raw_documents": documents,
        "user_notes": user_notes,
        "validation_retries": 0,
        "errors": [], "warnings": [], "token_usage": [],
        "computation_notes": [], "report_sections": {},
    }


async def run_analysis(state: FinAgentState) -> dict[str, Any]:
    analysis_id = state["analysis_id"]
    await store.init()
    await store.create(analysis_id, state["company_name"], state["use_case"],
                       state.get("company_code") or "",
                       state.get("company_industry") or "")

    loop_time = asyncio.get_event_loop().time()

    def progress(node: str, status: str, message: str) -> None:
        event = ProgressEvent(
            node=node, status=status, message=message,
            elapsed_seconds=round(asyncio.get_event_loop().time() - loop_time, 1),
        ).model_dump()
        hub.emit(analysis_id, event)

    graph = build_graph()
    config = {"configurable": {"progress": progress, "thread_id": analysis_id},
              "recursion_limit": 50}
    try:
        final_state = await graph.ainvoke(state, config=config)
        await store.complete(
            analysis_id,
            final_state.get("final_recommendation"),
            final_state.get("final_confidence"),
            final_state.get("risk_level"),
            final_state.get("report_paths"),
            _persistable(final_state),
        )
        hub.emit(analysis_id, {"node": "done", "status": "finished",
                               "message": final_state.get("final_recommendation") or "",
                               "elapsed_seconds": 0})
        return final_state
    except Exception as exc:
        logger.exception(f"Analysis {analysis_id} failed")
        await store.fail(analysis_id, str(exc))
        hub.emit(analysis_id, {"node": "done", "status": "failed",
                               "message": str(exc), "elapsed_seconds": 0})
        raise
    finally:
        hub.close(analysis_id)


def _persistable(state: dict) -> dict:
    """Trim bulky fields before persisting the snapshot."""
    drop = {"raw_documents", "report_markdown", "report_sections", "notes_data"}
    return {k: v for k, v in state.items() if k not in drop}
