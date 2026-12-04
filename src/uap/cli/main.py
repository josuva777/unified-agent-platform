"""Terminal CLI (`uap`) for Unified Agent Platform."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

import uvicorn

from uap.api.server import PlatformRuntime, create_app
from uap.core.config import Settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="uap", description="Unified Agent Platform CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_serve = sub.add_parser("serve", help="Start Web Studio & FastAPI control plane")
    p_serve.add_argument("--host", default=None)
    p_serve.add_argument("--port", type=int, default=None)

    sub.add_parser("status", help="Show live Hardware Governor, providers, and spend status")

    p_chat = sub.add_parser("chat", help="Send a prompt through the BYOK Router & PII Airlock")
    p_chat.add_argument("prompt")
    p_chat.add_argument("--provider", default=None)
    p_chat.add_argument("--model", default=None)

    p_mem = sub.add_parser("memory", help="Search or inspect the Git-backed .vault/")
    p_mem.add_argument("action", choices=["search", "history", "graph"])
    p_mem.add_argument("query", nargs="?", default="")

    args = parser.parse_args(argv)
    settings = Settings.from_env()

    if args.command == "serve":
        host = args.host or settings.host
        port = args.port or settings.port
        settings.host = host
        app = create_app(settings=settings)
        uvicorn.run(app, host=host, port=port)
        return 0

    rt = PlatformRuntime(settings=settings)

    if args.command == "status":
        print(
            json.dumps(
                {
                    "hardware": rt.hardware.snapshot().to_dict(),
                    "spend": rt.router.get_spend_summary(),
                    "providers": rt.router.list_providers(),
                },
                indent=2,
            )
        )
        return 0

    if args.command == "chat":
        res = asyncio.run(
            rt.router.chat(
                messages=[{"role": "user", "content": args.prompt}],
                provider=args.provider,
                model=args.model,
            )
        )
        print(res.content)
        print(
            f"\n[{res.provider}/{res.model} | tokens={res.prompt_tokens}+{res.completion_tokens} | cost=${res.usd_cost:.6f} | pii_redacted={res.pii_redacted_count}]",
            file=sys.stderr,
        )
        return 0

    if args.command == "memory":
        if args.action == "search":
            print(json.dumps(rt.vault.search(args.query), indent=2))
        elif args.action == "history":
            print(json.dumps(rt.vault.list_history(), indent=2))
        elif args.action == "graph":
            print(json.dumps(rt.vault.get_graph(), indent=2))
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
