"""Generate an API key for ACSRF API authentication.

Usage:
    python scripts/generate_api_key.py [--name <key_name>]

Options:
    --name <key_name>  Optional name for the key (default: "default")
    --show             Print the key to stdout
    --save             Save the key to artifacts/api_keys.json (default)
    --env              Print export command for shell

Examples:
    python scripts/generate_api_key.py
    python scripts/generate_api_key.py --name "my-app"
    python scripts/generate_api_key.py --show --name "production"
    python scripts/generate_api_key.py --env --name "CI/CD"
"""

from __future__ import annotations

import sys
import argparse

from acsrf.api.security import generate_api_key


def main():
    parser = argparse.ArgumentParser(
        description="Generate an API key for ACSRF API authentication"
    )
    parser.add_argument(
        "--name", "-n",
        default="default",
        help="Name for the API key (default: 'default')"
    )
    parser.add_argument(
        "--show", "-s",
        action="store_true",
        help="Print the key to stdout"
    )
    parser.add_argument(
        "--save", "-w",
        action="store_true",
        help="Save the key to artifacts/api_keys.json (default)"
    )
    parser.add_argument(
        "--env", "-e",
        action="store_true",
        help="Print export command for shell"
    )

    args = parser.parse_args()

    key = generate_api_key(args.name)

    # Print results
    if args.env:
        print(f"export ACSRF_API_KEY=\"{key}\"")
        print(f"# Or add to .env: ACSRF_API_KEY={key}")
    elif args.show:
        print(key)
    else:
        print(f"API key generated: {key}")
        print(f"Key name: {args.name}")
        print(f"Location: artifacts/api_keys.json")
        print()
        print("To use this key:")
        print(f"  1. Add to .env: ACSRF_API_KEY={key}")
        print("  2. Restart the ACSRF server")
        print("  3. Include header: X-API-KEY: <key>")


if __name__ == "__main__":
    main()