"""Human in the Loop (HITL) checkpoint — interactive finding review and remediation approval."""
from __future__ import annotations

import json
import sys

from acsrf.cli.neo4j_helpers import get_driver, resolve_neo4j_config
from acsrf.agents.correlation.prompts import EXPLAIN_PROMPT
from acsrf.findings.explanation_context import build_explanation_context
from acsrf.agents.nl2cypher.agent import run_nl2cypher
from acsrf.agents.interviewer.agent import run_interviewer_agent
from acsrf.llm import get_llm_backend
from acsrf.llm.extraction import strip_reasoning


def hitl_control_tower(compiled, config, state, cli_args) -> None:
    """Interactive HITL loop for reviewing findings and approving remediation.

    Commands: list, explain <id>, verify <id> [q], approve <id|all>,
              reject <id>, fix, exit
    """
    findings = state.get("findings", [])
    approved = []
    rejected = []

    print(f"\n{'*'*60}")
    print(f"  🛰️  ACSRF HITL CHECKPOINT")
    print(f"{'*'*60}")
    print(f"  {len(findings)} Findings identified for review.")

    # Always persist the current audit log so developers can inspect AI decisions
    from acsrf.orchestrator.graph import save_audit_log
    save_audit_log(state)
    print("  [✓] Audit log auto-saved to artifacts/orchestrator_audit.json")

    while True:
        print(f"\n--- COMMANDS: list, explain <id>, verify <id> [q], approve <id>, reject <id>, fix, exit ---")
        cmd_input = input("acsrf-tower> ").strip()
        if not cmd_input:
            continue

        parts = cmd_input.split(" ", 2)
        cmd = parts[0].lower()
        args = parts[1:]

        if cmd == "list":
            print(f"\n{'ID':<5} | {'SEVERITY':<8} | {'TITLE'}")
            print("-" * 50)
            for i, f in enumerate(findings, 1):
                status = "✅" if f in approved else "❌" if f in rejected else "  "
                print(f"{i:<5} | {f.get('severity','?'):<8} | {status} {f.get('title','Untitled')}")

        elif cmd == "explain" and args:
            idx = int(args[0]) - 1
            if 0 <= idx < len(findings):
                f = findings[idx]
                print(f"\n[*] Requesting AI explanation for: {f['title']}...")
                llm = get_llm_backend()
                inv_log = state.get("investigation_log", [])
                log_str = "\n".join([f"Cycle {e['cycle']} | {e['action']}: {e['result'][:200]}" for e in inv_log])
                uri, user, password = resolve_neo4j_config(cli_args)
                driver = get_driver(uri, user, password)

                try:
                    evidence = build_explanation_context(f, driver)
                    resp = llm.generate(
                        prompt=EXPLAIN_PROMPT.format(
                            finding_json=json.dumps(f, indent=2),
                            evidence_json=json.dumps(evidence, indent=2),
                            investigation_log=log_str
                        ),
                        system="You are an expert security analyst explaining risks to a human operator."
                    )
                finally:
                    driver.close()
                resp = strip_reasoning(resp)
                print(f"\nAI EXPLANATION:\n{'-'*20}\n{resp}\n{'-'*20}")
            else:
                print("Invalid index.")

        elif cmd == "verify" and args:
            idx = int(args[0]) - 1
            if 0 <= idx < len(findings):
                f = findings[idx]
                question = args[1] if len(args) > 1 else f"Show me the path and relevant resources for finding: {f['title']}"
                print(f"\n[*] Calling NL2Cypher to verify: '{question}'...")

                uri, user, password = resolve_neo4j_config(cli_args)
                driver = get_driver(uri, user, password)
                llm = get_llm_backend()

                try:
                    res = run_nl2cypher(question, driver, llm, summarize=True)
                    print(f"\nVERIFICATION RESULTS:\n{'-'*20}")
                    print(f"Cypher: {res.cypher}")
                    print(f"\nSummary: {res.summary}")
                    if res.has_graph:
                        print(f"Graph: {len(res.graph_data['nodes'])} nodes, {len(res.graph_data['edges'])} edges")
                    print(f"{'-'*20}")
                except Exception as e:
                    print(f"Verification failed: {e}")
                finally:
                    driver.close()
            else:
                print("Invalid index.")

        elif cmd == "approve" and args:
            if args[0].lower() == "all":
                approved = list(findings)
                rejected = []
                print("All findings approved.")
            else:
                idx = int(args[0]) - 1
                if 0 <= idx < len(findings) and findings[idx] not in approved:
                    approved.append(findings[idx])
                    if findings[idx] in rejected: rejected.remove(findings[idx])
                    print(f"Approved: {findings[idx]['title']}")

        elif cmd == "reject" and args:
            idx = int(args[0]) - 1
            if 0 <= idx < len(findings) and findings[idx] not in rejected:
                rejected.append(findings[idx])
                if findings[idx] in approved: approved.remove(findings[idx])
                print(f"Rejected: {findings[idx]['title']}")

        elif cmd == "fix":
            if not approved:
                print("No findings approved for remediation. Use 'approve <id>' first.")
                continue

            # ── Business Context Interview Loop (Unskippable) ────────
            print(f"\n{'='*60}")
            print(f"  📋 BUSINESS CONTEXT INTERVIEW")
            print(f"  You must provide business constraints for each finding.")
            print(f"{'='*60}")

            llm = get_llm_backend()
            for i, finding in enumerate(approved, 1):
                print(f"\n── Finding {i}/{len(approved)}: {finding.get('title', 'Untitled')} ──")

                # Ask the Interviewer Agent to generate a targeted question
                try:
                    question = run_interviewer_agent(finding, llm)
                    print(f"\n  \033[36m{question}\033[0m")  # Cyan
                except Exception as exc:
                    print(f"  [!] Interviewer agent error: {exc}")
                    print(f"  Falling back to generic prompt.")
                    question = "What is the legitimate business purpose of the resources in this finding, and what specific access do they require?"
                    print(f"\n  \033[36m{question}\033[0m")

                # Unskippable: user MUST provide context
                user_context = ""
                while not user_context.strip():
                    user_context = input("\nacsrf-interview> ")
                    if not user_context.strip():
                        print("  ⚠️  Business context is required. Please describe the legitimate use.")

                finding["business_context"] = user_context.strip()
                print(f"  ✅ Context saved for: {finding.get('title', 'Untitled')}")

            # ── End Interview Loop ───────────────────────────────────
            print(f"\n{'='*60}")
            print(f"  Interview complete. Proceeding to remediation.")
            print(f"{'='*60}")

            update = {
                "human_approved": True,
                "approved_for_remediation": approved,
                "false_positives": rejected
            }
            compiled.update_state(config, update, as_node="hitl_gate")
            print(f"\n[*] Proceeding to remediation with {len(approved)} approved findings...")
            break

        elif cmd == "exit":
            print("Exiting without remediation.")
            sys.exit(0)
