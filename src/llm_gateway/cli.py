"""Command line: start the gateway and manage its keys."""

from __future__ import annotations

import argparse
import contextlib
import math
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

import uvicorn

from .app import create_app
from .config import ConfigError, Settings
from .demo import DemoUpstream
from .gateway import NANO
from .store import Store

DEMO_KEY = "demo-key"


def _budget(text: str) -> int:
    try:
        value = float(text)
    except ValueError:
        value = -1
    if not math.isfinite(value) or not 0 <= value <= 1_000_000:
        raise argparse.ArgumentTypeError("must be a dollar amount between 0 and 1000000")
    return round(value * NANO)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="llm-gateway", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    serve = commands.add_parser("serve", help="start the gateway")
    serve.add_argument("--demo", action="store_true", help="no model, no key, canned answers")
    serve.add_argument("--config", type=Path, help="TOML file (default: the packaged one)")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)

    keys = commands.add_parser("keys", help="manage gateway keys").add_subparsers(
        dest="action", required=True
    )
    create = keys.add_parser("create", help="create a key and print it once")
    create.add_argument("name")
    create.add_argument("--monthly-budget-usd", type=_budget, required=True, dest="budget")
    listing = keys.add_parser("list", help="show keys, budgets and spend")
    revoke = keys.add_parser("revoke", help="disable a key")
    revoke.add_argument("id")
    for command in (create, listing, revoke):
        command.add_argument("--database", default="gateway.db")
    return parser


def _keys(args: argparse.Namespace) -> int:
    with contextlib.closing(Store(args.database)) as store:
        if args.action == "create":
            key_id, secret = store.create_key(args.name, args.budget)
            print(f"{key_id}  {args.name}\n{secret}\nStore it now. It cannot be shown again.")
        elif args.action == "list":
            for key_id, name, active, usage in store.list_keys():
                state = "active" if active else "revoked"
                spent, budget = usage.spent / NANO, usage.budget / NANO
                print(f"{key_id}  {state:7}  ${spent:.6f} of ${budget:.2f} this month  {name}")
        elif not store.revoke_key(args.id):
            print(f"No key with id {args.id}.", file=sys.stderr)
            return 1
    return 0


def _serve_demo(args: argparse.Namespace) -> None:
    with DemoUpstream().serve() as url, tempfile.TemporaryDirectory() as folder:
        settings = Settings.load(args.config, demo_url=url)
        with contextlib.closing(Store(str(Path(folder) / "demo.db"))) as store:
            store.create_key("demo", 1 * NANO, DEMO_KEY)
            print(
                f"DEMO MODE: no model is called, answers are placeholders, data is temporary.\n"
                f"Gateway key: {DEMO_KEY} (budget $1.00)",
                flush=True,
            )
            uvicorn.run(create_app(settings, store), host=args.host, port=args.port)


def _serve_live(args: argparse.Namespace) -> None:
    settings = Settings.load(args.config)
    models = [tier.model for tier in settings.tiers.values()]
    if len(set(models)) == 1:
        print(
            f"Note: all tiers use {models[0]}, so routing saves nothing. Set LLM_MODEL_SMALL, "
            "LLM_MODEL_MEDIUM and LLM_MODEL_LARGE to use different models.",
            file=sys.stderr,
        )
    with contextlib.closing(Store(settings.gateway.database)) as store:
        if not any(active for _, _, active, _ in store.list_keys()):
            print(
                "Note: there is no gateway key yet. Create one with: "
                "llm-gateway keys create my-app --monthly-budget-usd 5",
                file=sys.stderr,
            )
        uvicorn.run(create_app(settings, store), host=args.host, port=args.port)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "keys":
            return _keys(args)
        (_serve_demo if args.demo else _serve_live)(args)
    except ConfigError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    return 0
