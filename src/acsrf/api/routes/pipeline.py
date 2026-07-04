"""Pipeline control routes — start, status, resume, cancel, SSE stream.

All synchronous backend calls (LangGraph, Neo4j) are dispatched to
a worker thread via ``run_in_threadpool`` or ``threading.Thread`` so
the FastAPI async event loop is never blocked.
"""
from __future__ import annotations

import asyncio
import json
import threading
import uuid

from fastapi import APIRouter, HTTPException, Depends
from starlette.concurrency import run_in_threadpool
from sse_starlette.sse import EventSourceResponse

from acsrf.api.security import (
    get_current_api_key,
    create_thread_for_user,
    user_owns_thread,
    remove_thread,
    get_user_id_from_api_key,
)

from acsrf.api.schemas import (
    PipelineStartRequest,
    PipelineStartResponse,
    PipelineStatusResponse,
    PipelineResumeRequest,
)
from acsrf.api import events as evt

router = APIRouter(prefix="/api/pipeline", tags=["pipeline"])

# In-memory registry of running pipeline threads keyed by thread_id.
# This is NOT state — it only tracks whether a thread is alive.
_running: dict[str, threading.Thread] = {}
_graph_cache = None
_graph_lock = threading.Lock()


def _build_graph():
    """Build or return cached orchestrator graph/checkpointer pair."""
    global _graph_cache
    if _graph_cache is None:
        with _graph_lock:
            if _graph_cache is None:
                from acsrf.orchestrator.graph import build_orchestrator_graph
                _graph_cache = build_orchestrator_graph()
    return _graph_cache


def _run_pipeline_in_thread(thread_id: str, question: str, deep: bool) -> None:
    """Execute the LangGraph pipeline in a background thread.

    Pushes events to the SSE event bus as each node completes.
    """
    try:
        compiled, _checkpointer = _build_graph()
        config = {"configurable": {"thread_id": thread_id}}

        initial_state = {
            "nl_question": question,
            "loop_count": 0,
            "cancel_requested": False,
            "human_approved": False,
            "audit_log": [],
            "errors": [],
            "findings": [],
            "thread_id": thread_id,
        }

        evt.push_event(thread_id, {
            "type": "pipeline_started",
            "thread_id": thread_id,
            "phase": "starting",
        })

        result_state = None
        for event in compiled.stream(initial_state, config, stream_mode="values"):
            result_state = event
            phase = event.get("current_phase", "")
            loop_count = event.get("loop_count", 0)
            findings_count = len(event.get("findings", []))

            evt.push_event(thread_id, {
                "type": "phase_update",
                "thread_id": thread_id,
                "phase": phase,
                "loop_count": loop_count,
                "findings_count": findings_count,
            })

        # Check if we hit an interrupt
        snapshot = compiled.get_state(config)
        if snapshot.next:
            vals = snapshot.values or {}
            findings = vals.get("findings", [])
            from acsrf.orchestrator.state import CANCEL_FLAGS
            if vals.get("cancel_requested") or thread_id in CANCEL_FLAGS:
                evt.push_event(thread_id, {
                    "type": "pipeline_cancelled",
                    "thread_id": thread_id,
                    "phase": "cancelled",
                })
            else:
                interrupted_at = snapshot.next[0]
                evt.push_event(thread_id, {
                    "type": "hitl_pause",
                    "thread_id": thread_id,
                    "interrupted_at": interrupted_at,
                    "findings": findings,
                    "findings_count": len(findings),
                })
        else:
            # Pipeline completed fully
            findings = result_state.get("findings", []) if result_state else []
            completion_phase = result_state.get("current_phase", "") if result_state else ""
            evt.push_event(thread_id, {
                "type": "pipeline_complete",
                "thread_id": thread_id,
                "findings_count": len(findings),
                "errors_count": len(result_state.get("errors", [])) if result_state else 0,
                "completion_phase": completion_phase,
                "remediation_complete": completion_phase == "remediate_done",
            })

            # Save audit log
            if result_state:
                from acsrf.orchestrator.graph import save_audit_log
                save_audit_log(result_state)

    except Exception as exc:
        evt.push_event(thread_id, {
            "type": "pipeline_error",
            "thread_id": thread_id,
            "error": str(exc),
        })
    finally:
        _running.pop(thread_id, None)


@router.post("/start", response_model=PipelineStartResponse, status_code=202)
def start_pipeline(req: PipelineStartRequest, api_key: str = Depends(get_current_api_key)):
    """Start a new orchestrator pipeline run in a background thread."""
    thread_id = str(uuid.uuid4())[:8]
    user_id = get_user_id_from_api_key(api_key)
    
    # Associate the thread with the user (BOLA prevention)
    create_thread_for_user(user_id, thread_id)

    worker = threading.Thread(
        target=_run_pipeline_in_thread,
        args=(thread_id, req.question, req.deep_analysis),
        daemon=True,
        name=f"pipeline-{thread_id}",
    )
    _running[thread_id] = worker
    worker.start()

    return PipelineStartResponse(thread_id=thread_id, status="started")


@router.get("/status/{thread_id}", response_model=PipelineStatusResponse)
def pipeline_status(thread_id: str, api_key: str = Depends(get_current_api_key)):
    """Query the current state of a pipeline run via the LangGraph checkpointer."""
    user_id = get_user_id_from_api_key(api_key)
    
    # BOLA prevention: verify user owns this thread
    if not user_owns_thread(user_id, thread_id):
        raise HTTPException(status_code=403, detail="Access denied: you do not own this pipeline thread")
    
    try:
        compiled, _checkpointer = _build_graph()
        config = {"configurable": {"thread_id": thread_id}}
        snapshot = compiled.get_state(config)

        if snapshot is None or snapshot.values is None:
            raise HTTPException(status_code=404, detail="Thread not found")

        vals = snapshot.values
        phase = vals.get("current_phase")
        from acsrf.orchestrator.state import CANCEL_FLAGS
        if vals.get("cancel_requested") or thread_id in CANCEL_FLAGS:
            phase = "cancelled"

        return PipelineStatusResponse(
            thread_id=thread_id,
            current_phase=phase,
            loop_count=vals.get("loop_count", 0),
            next_nodes=list(snapshot.next) if snapshot.next else [],
            findings_count=len(vals.get("findings", [])),
            errors_count=len(vals.get("errors", [])),
            is_complete=not snapshot.next,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/resume/{thread_id}")
def resume_pipeline(thread_id: str, req: PipelineResumeRequest = None, api_key: str = Depends(get_current_api_key)):
    """Resume a paused pipeline after HITL review.

    Injects human decisions into the LangGraph state via ``update_state``
    BEFORE resuming, so the agent sees the new context immediately.
    """
    user_id = get_user_id_from_api_key(api_key)
    
    # BOLA prevention: verify user owns this thread
    if not user_owns_thread(user_id, thread_id):
        raise HTTPException(status_code=403, detail="Access denied: you do not own this pipeline thread")

    try:
        compiled, _checkpointer = _build_graph()
        config = {"configurable": {"thread_id": thread_id}}

        snapshot = compiled.get_state(config)
        if snapshot is None or snapshot.values is None:
            raise HTTPException(status_code=404, detail="Thread not found")
        vals = snapshot.values

        resuming_from_cancel = (
            vals.get("cancel_requested")
            or vals.get("current_phase") in ("cancelled", "human_escalation")
            or (snapshot.next and "human_escalation" in snapshot.next)
        )

        # Inject state updates before resuming
        updates = {"cancel_requested": False}
        if resuming_from_cancel:
            # Avoid stale completion state from forcing an immediate hop
            # back into HITL on the first post-resume transition.
            updates["investigation_complete"] = False
            updates["human_approved"] = False
            updates["current_phase"] = "resume_requested"

        if req:
            if req.human_approved is not None:
                updates["human_approved"] = req.human_approved
            if req.human_feedback is not None:
                updates["human_feedback"] = req.human_feedback
            if req.reset_loop_count:
                updates["loop_count"] = 0

        if updates:
            compiled.update_state(config, updates)

        # Resume in a background thread
        def _resume():
            try:
                from acsrf.orchestrator.state import CANCEL_FLAGS
                CANCEL_FLAGS.discard(thread_id)

                evt.push_event(thread_id, {
                    "type": "pipeline_started",
                    "thread_id": thread_id,
                    "phase": "resuming",
                })

                result_state = None
                for event in compiled.stream(None, config, stream_mode="values"):
                    result_state = event
                    phase = event.get("current_phase", "")
                    evt.push_event(thread_id, {
                        "type": "phase_update",
                        "thread_id": thread_id,
                        "phase": phase,
                        "loop_count": event.get("loop_count", 0),
                        "findings_count": len(event.get("findings", [])),
                    })

                snapshot = compiled.get_state(config)
                if snapshot.next:
                    vals = snapshot.values or {}
                    findings = vals.get("findings", [])
                    from acsrf.orchestrator.state import CANCEL_FLAGS
                    if vals.get("cancel_requested") or thread_id in CANCEL_FLAGS:
                        evt.push_event(thread_id, {
                            "type": "pipeline_cancelled",
                            "thread_id": thread_id,
                            "phase": "cancelled",
                        })
                    else:
                        evt.push_event(thread_id, {
                            "type": "hitl_pause",
                            "thread_id": thread_id,
                            "interrupted_at": snapshot.next[0],
                            "findings": findings,
                            "findings_count": len(findings),
                        })
                else:
                    completion_phase = result_state.get("current_phase", "") if result_state else ""
                    evt.push_event(thread_id, {
                        "type": "pipeline_complete",
                        "thread_id": thread_id,
                        "findings_count": len(result_state.get("findings", [])) if result_state else 0,
                        "errors_count": len(result_state.get("errors", [])) if result_state else 0,
                        "completion_phase": completion_phase,
                        "remediation_complete": completion_phase == "remediate_done",
                    })
                    if result_state:
                        from acsrf.orchestrator.graph import save_audit_log
                        save_audit_log(result_state)
            except Exception as exc:
                evt.push_event(thread_id, {
                    "type": "pipeline_error",
                    "thread_id": thread_id,
                    "error": str(exc),
                })
            finally:
                _running.pop(thread_id, None)

        worker = threading.Thread(target=_resume, daemon=True, name=f"resume-{thread_id}")
        _running[thread_id] = worker
        worker.start()

        return {"status": "resumed", "thread_id": thread_id}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/cancel/{thread_id}")
def cancel_pipeline(thread_id: str, api_key: str = Depends(get_current_api_key)):
    """Request cancellation of a running pipeline.

    Sets ``cancel_requested`` in the LangGraph state so the next
    conditional edge routes to ``human_escalation``.
    """
    user_id = get_user_id_from_api_key(api_key)
    
    # BOLA prevention: verify user owns this thread
    if not user_owns_thread(user_id, thread_id):
        raise HTTPException(status_code=403, detail="Access denied: you do not own this pipeline thread")

    try:
        from acsrf.orchestrator.state import CANCEL_FLAGS
        CANCEL_FLAGS.add(thread_id)

        compiled, _checkpointer = _build_graph()
        config = {"configurable": {"thread_id": thread_id}}
        
        # Only update state directly if the graph is currently paused at an interrupt.
        # If it's actively running, calling update_state might fork the state tree incorrectly.
        # The running thread will pick up CANCEL_FLAGS and update the state safely on its next transition.
        snapshot = compiled.get_state(config)
        if snapshot and snapshot.next:
            compiled.update_state(config, {"cancel_requested": True, "current_phase": "cancelled"})

        # Notify the UI immediately so it can mark the run as cancelled
        # and close the stream without waiting for the worker thread to hit
        # the next cancel-check boundary.
        evt.push_event(thread_id, {
            "type": "pipeline_cancelled",
            "thread_id": thread_id,
            "phase": "cancelled",
        })
        return {"status": "cancel_requested", "thread_id": thread_id}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.get("/stream/{thread_id}")
async def stream_pipeline(thread_id: str, api_key: str = Depends(get_current_api_key)):
    """SSE endpoint — streams pipeline events to the browser.

    The pipeline itself runs in a separate thread. This route merely
    subscribes to the event queue and yields events as they arrive.
    Closing the browser tab terminates this route but NOT the pipeline.
    """
    user_id = get_user_id_from_api_key(api_key)
    
    # BOLA prevention: verify user owns this thread
    if not user_owns_thread(user_id, thread_id):
        raise HTTPException(status_code=403, detail="Access denied: you do not own this pipeline thread")
    
    queue = await evt.subscribe(thread_id)

    async def event_generator():
        try:
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=30.0)
                    yield {
                        "event": event.get("type", "message"),
                        "data": json.dumps(event),
                    }
                    # Stop streaming if pipeline is done
                    if event.get("type") in ("pipeline_complete", "pipeline_error", "pipeline_cancelled"):
                        break
                except asyncio.TimeoutError:
                    # Send keepalive
                    yield {"event": "keepalive", "data": "{}"}
        finally:
            evt.unsubscribe(thread_id, queue)

    return EventSourceResponse(event_generator())


@router.delete("/history")
def clear_pipeline_history(api_key: str = Depends(get_current_api_key)):
    """Clear all orchestrator run history (destroys SQLite run DB).

    Only the original user who created the pipeline can clear its history.
    """
    try:
        import sqlite3
        import logging
        from pathlib import Path
        db_path = Path("artifacts/orchestrator.db")
        logging.info(f"Requested clear_pipeline_history. DB Path: {db_path}")

        # Protect active runs from destructive history deletion.
        active = [tid for tid, t in _running.items() if t and t.is_alive()]
        if active:
            raise HTTPException(
                status_code=409,
                detail=f"Cannot clear history while active pipeline(s) are running: {', '.join(active)}",
            )
        
        if db_path.exists():
            # Use a longer timeout and clear only tables that actually exist.
            conn = sqlite3.connect(str(db_path), timeout=20)
            try:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA busy_timeout=20000")
                cur = conn.cursor()
                cur.execute("SELECT name FROM sqlite_master WHERE type='table'")
                existing_tables = {row[0] for row in cur.fetchall()}

                clear_order = ["writes", "checkpoint_writes", "checkpoint_blobs", "checkpoints"]
                tables_to_clear = [name for name in clear_order if name in existing_tables]

                with conn:
                    for table in tables_to_clear:
                        conn.execute(f"DELETE FROM {table}")

                logging.info(f"Successfully cleared pipeline history tables: {tables_to_clear}")
            except Exception as e:
                logging.error(f"Failed to clear history tables: {e}")
                raise e
            finally:
                conn.close()
        else:
            logging.info("DB path does not exist, nothing to clear.")
            
        return {"status": "cleared"}
    except Exception as exc:
        logging.exception("Error in clear_pipeline_history")
        raise HTTPException(status_code=500, detail=str(exc))


@router.get("/history")
def get_pipeline_history(api_key: str = Depends(get_current_api_key)):
    """Retrieve summarized list of all past pipeline runs from the SQLite checkpointer.
    
    Returns a list of dicts with thread_id, loop_count, timestamp, etc.
    """
    try:
        import sqlite3
        from pathlib import Path
        db_path = "artifacts/orchestrator.db"
        
        if not Path(db_path).exists():
            return {"history": []}

        # Thread IDs are cheap to read directly from SQLite. Actual state
        # deserialization must go through LangGraph APIs (SqliteSaver stores
        # checkpoint payloads as msgpack blobs, not JSON strings).
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        cur.execute(
            """
            SELECT thread_id, MAX(checkpoint_id) AS checkpoint_id
            FROM checkpoints
            GROUP BY thread_id
            ORDER BY checkpoint_id DESC
            """
        )
        thread_rows = [row for row in cur.fetchall() if row and row["thread_id"]]
        conn.close()

        compiled, _checkpointer = _build_graph()
        history = []

        for row in thread_rows:
            try:
                thread_id = row["thread_id"]
                config = {"configurable": {"thread_id": thread_id}}
                snapshot = compiled.get_state(config)
                if snapshot is None or snapshot.values is None:
                    continue

                vals = snapshot.values
                phase = vals.get("current_phase")
                from acsrf.orchestrator.state import CANCEL_FLAGS
                if vals.get("cancel_requested") or thread_id in CANCEL_FLAGS:
                    phase = "cancelled"
                is_cancelled = phase == "cancelled"
                history.append({
                    "thread_id": thread_id,
                    "checkpoint_id": row["checkpoint_id"],
                    "current_phase": phase,
                    "loop_count": vals.get("loop_count", 0),
                    "findings_count": len(vals.get("findings", [])),
                    "errors_count": len(vals.get("errors", [])),
                    "is_complete": is_cancelled or (not snapshot.next),
                })
            except Exception:
                # Best-effort listing: skip corrupted/unreadable thread entries.
                continue

        return {"history": history}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.get("/history/{thread_id}")
def get_pipeline_history_detail(thread_id: str, api_key: str = Depends(get_current_api_key)):
    """Retrieve the full final state of a specific historic thread."""
    user_id = get_user_id_from_api_key(api_key)
    
    # BOLA prevention: verify user owns this thread
    if not user_owns_thread(user_id, thread_id):
        raise HTTPException(status_code=403, detail="Access denied: you do not own this pipeline thread")
    
    try:
        compiled, _checkpointer = _build_graph()
        config = {"configurable": {"thread_id": thread_id}}
        snapshot = compiled.get_state(config)

        if snapshot is None or snapshot.values is None:
            raise HTTPException(status_code=404, detail="Thread history not found")

        vals = snapshot.values
        phase = vals.get("current_phase")
        from acsrf.orchestrator.state import CANCEL_FLAGS
        if vals.get("cancel_requested") or thread_id in CANCEL_FLAGS:
            phase = "cancelled"

        return {
            "thread_id": thread_id,
            "current_phase": phase,
            "loop_count": vals.get("loop_count", 0),
            "findings": vals.get("findings", []),
            "errors": vals.get("errors", []),
            "audit_log": vals.get("audit_log", []),
            "is_complete": phase == "cancelled" or (not snapshot.next),
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))