"""Точка входа для консольного исполняемого файла LiteLLM Proxy.

Используется в frozen-сборке: GUI-приложение запускает этот .exe как дочерний
процесс и читает его stdout для журнала.
"""

from __future__ import annotations

import sys


def _force_utf8_stdio() -> None:
    """LiteLLM печатает баннер с юникод-символами.

    В frozen-сборке PYTHONIOENCODING не применяется к уже созданным потокам,
    поэтому перенастраиваем stdout/stderr явно.
    """
    for stream_name in ("stdout", "stderr"):
        stream = getattr(sys, stream_name, None)
        if stream is None:
            continue
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def main() -> int:
    _force_utf8_stdio()
    from litellm.proxy.proxy_cli import run_server

    argv = sys.argv[1:]
    if argv and argv[0] == "--litellm-proxy":
        argv = argv[1:]
    sys.argv = ["litellm"] + argv
    run_server()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
