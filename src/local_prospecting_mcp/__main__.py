"""CLI entrypoint supporting `stdio` (MCP local) and `http` (Make.com + MCP Streamable HTTP)."""

from __future__ import annotations

import argparse
import sys

import uvicorn

from local_prospecting_mcp.http_app import create_app
from local_prospecting_mcp.mcp_server import run_stdio


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="local-prospecting-mcp",
        description="Servidor MCP híbrido e API REST para prospecção local com Google Places API (New).",
    )
    subparsers = parser.add_subparsers(dest="mode")

    subparsers.add_parser(
        "stdio",
        help="Executa o servidor MCP via stdio (padrão para agentes locais).",
    )

    http_parser = subparsers.add_parser(
        "http",
        help="Executa o servidor HTTP híbrido (API Make.com em /api/* + MCP Streamable HTTP em /mcp).",
    )
    http_parser.add_argument("--host", default="127.0.0.1", help="Host de escuta (padrão: 127.0.0.1)")
    http_parser.add_argument("--port", type=int, default=8000, help="Porta HTTP (padrão: 8000)")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    mode = args.mode or "stdio"
    if mode == "stdio":
        run_stdio()
        return 0
    if mode == "http":
        app = create_app(host=args.host)
        uvicorn.run(app, host=args.host, port=args.port)
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
