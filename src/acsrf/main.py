"""CLI entrypoint for ACSRF — Agentic Cloud Security & Remediation Framework.

This file is intentionally slim: it only builds the argparse parser
and dispatches to the appropriate command module.
"""
import argparse
from dotenv import load_dotenv

from acsrf.cli.commands import cmd_init_db, cmd_enum_real, cmd_run_queries, cmd_query_nl
from acsrf.cli.orchestrate import cmd_orchestrate


def build_parser() -> argparse.ArgumentParser:
    """Build the ACSRF argument parser with all subcommands."""
    parser = argparse.ArgumentParser(
        description="ACSRF — Agentic Cloud-Native Security & Remediation Framework",
    )
    parser.add_argument("--uri", default=None)
    parser.add_argument("--user", default=None)
    parser.add_argument("--password", default=None)

    # Orchestrator args on the top-level parser (default mode)
    parser.add_argument("--question", type=str,
                        default="Given a malicious user already has initial access somewhere in the environment (doesn't matter where, because it could be multiple entry points, high privilege, low privilege), what can they access that they might find as high value targets, and can they escalate their privileges in case their current privileges don't allow them access, to access things, and do things that would be detrimental?",
                        help="Security question for the analysis agent")
    parser.add_argument("--deep-analysis", action="store_true",
                        help="Run holistic cross-correlation analysis at the end")
    parser.add_argument("--resume", type=str, default=None,
                        help="Resume a previous pipeline run by thread ID")

    sub = parser.add_subparsers(dest="command")

    sub_init = sub.add_parser("init-db", help="Create Neo4j constraints")
    sub_init.set_defaults(func=cmd_init_db)

    sub_real = sub.add_parser("enum-real", help="Enumerate real AWS resources and ingest results")
    sub_real.set_defaults(func=cmd_enum_real)

    sub_queries = sub.add_parser("run-queries", help="Run predefined queries")
    sub_queries.set_defaults(func=cmd_run_queries)

    sub_nl = sub.add_parser("query-nl", help="Ask a natural-language security question")
    sub_nl.add_argument("question", type=str, help="Your security question in plain English")
    sub_nl.add_argument("--no-summary", action="store_true", help="Skip LLM summarization of results")
    sub_nl.set_defaults(func=cmd_query_nl)

    sub_serve = sub.add_parser("serve", help="Launch the web dashboard API server")
    sub_serve.add_argument("--host", default="0.0.0.0", help="Bind address")
    sub_serve.add_argument("--port", type=int, default=8000, help="Port number")
    sub_serve.set_defaults(func=cmd_serve)

    return parser


def main() -> None:
    """Load environment variables, parse args, and dispatch."""
    load_dotenv()
    parser = build_parser()
    args = parser.parse_args()

    # Default to orchestrator when no subcommand is given
    func = getattr(args, "func", None)
    if func is None:
        cmd_orchestrate(args)
    else:
        func(args)


def cmd_serve(args) -> None:
    """Launch the FastAPI dashboard API server."""
    import uvicorn
    from acsrf.api.app import create_app

    app = create_app()
    print(f"Starting ACSRF Dashboard API on {args.host}:{args.port}")
    print(f"API docs: http://{args.host}:{args.port}/docs")
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
