"""Full LangGraph orchestrator pipeline runner."""
from __future__ import annotations

import uuid

from acsrf.cli.neo4j_helpers import driver_from_args
from acsrf.cli.control_tower import hitl_control_tower
from acsrf.graph.schema_init import init_constraints
from acsrf.orchestrator.graph import build_orchestrator_graph, save_audit_log
from acsrf.llm import is_gemini_backend


def cmd_orchestrate(args) -> None:
    """Run the full ACSRF analysis pipeline with HITL interrupts."""
    question = args.question
    deep = args.deep_analysis
    thread_id = args.resume or str(uuid.uuid4())[:8]

    # Guard: deep analysis requires a large-context-window backend (Gemini)
    if deep and not is_gemini_backend():
        print("[!] Warning: --deep-analysis requires the Gemini backend (large context window).")
        print("    Current backend does not support one-shot deep analysis. Flag ignored.")
        deep = False

    print(f"\n{'='*60}")
    print(f"  ACSRF Orchestrator (LangGraph)")
    print(f"{'='*60}")
    print(f"  Question : {question}")
    print(f"  Thread   : {thread_id}")
    print(f"  Deep mode: {'ON' if deep else 'OFF'}")
    print(f"{'='*60}\n")

    # Auto-initialize Neo4j constraints
    try:
        driver = driver_from_args(args)
        init_constraints(driver)
        driver.close()
        print("  [*] Neo4j constraints auto-initialized successfully.\n")
    except Exception as e:
        print(f"[!] Warning: Could not auto-initialize Neo4j constraints: {e}\n")

    compiled, checkpointer = build_orchestrator_graph()
    config = {"configurable": {"thread_id": thread_id}}

    # Initial state
    initial_state = {
        "nl_question": question,
        "loop_count": 0,
        "cancel_requested": False,
        "human_approved": False,
        "audit_log": [],
        "errors": [],
        "findings": [],
    }

    # First run — will pause at interrupt_before nodes
    print("[*] Starting pipeline...\n")
    result_state = None

    try:
        for event in compiled.stream(initial_state, config, stream_mode="values"):
            result_state = event
            phase = event.get("current_phase", "")
            if phase:
                print(f"  [{phase}]")
    except Exception as exc:
        print(f"\n[!] Pipeline error: {exc}")
        if result_state:
            save_audit_log(result_state)
            print(f"  Audit log saved to artifacts/orchestrator_audit.json")
        return

    if result_state is None:
        print("[!] No state returned.")
        return

    # Check if we hit an interrupt (HITL gate or human escalation)
    snapshot = compiled.get_state(config)
    while snapshot.next:
        interrupted_at = snapshot.next[0] if snapshot.next else "unknown"
        print(f"\n{'='*60}")
        print(f"  PAUSED at: {interrupted_at}")
        print(f"{'='*60}")

        # Show findings summary
        findings = result_state.get("findings", [])
        print(f"\n  Findings so far: {len(findings)}")
        for f in findings:
            sev = f.get("severity", "?")
            title = f.get("title", "Untitled")
            print(f"    [{sev}] {title}")

        # Show errors if any
        errors = result_state.get("errors", [])
        if errors:
            print(f"\n  Errors: {len(errors)}")
            for e in errors:
                print(f"    ! {e}")

        # Human decision
        if interrupted_at == "hitl_gate":
            hitl_control_tower(compiled, config, result_state, args)
        elif interrupted_at == "human_escalation":
            print("\n  The pipeline hit its loop limit or a cancel was requested.")
            print("  Options:")
            print("    [c] Continue investigating (reset loop counter)")
            print("    [r] Proceed to Review / Remediation phase")
            print("    [s] Stop here completely")
            choice = input("\n  Your choice (c/r/s): ").strip().lower()

            if choice == "c":
                compiled.update_state(config, {"loop_count": 0, "cancel_requested": False})
            elif choice == "r":
                compiled.update_state(config, {"investigation_complete": True, "cancel_requested": False})
            else:
                print("\n  Pipeline stopped by human.")
                save_audit_log(result_state)
                print(f"  Audit log saved to artifacts/orchestrator_audit.json")
                return

        # Resume from interrupt
        print("\n[*] Resuming pipeline...\n")
        for event in compiled.stream(None, config, stream_mode="values"):
            result_state = event
            phase = event.get("current_phase", "")
            if phase:
                print(f"  [{phase}]")

        snapshot = compiled.get_state(config)

    # Pipeline complete
    print(f"\n{'='*60}")
    print(f"  Pipeline Complete")
    print(f"{'='*60}")

    findings = result_state.get("findings", [])
    print(f"  Total findings: {len(findings)}")
    print(f"  Total errors: {len(result_state.get('errors', []))}")
    print(f"  Total audit entries: {len(result_state.get('audit_log', []))}")

    save_audit_log(result_state)
    print(f"\n  Audit log saved to: artifacts/orchestrator_audit.json")
