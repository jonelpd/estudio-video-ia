"""Lanzador de escritorio: abre Estudio Video IA en su propia ventana.

Arranca el servidor local en un puerto libre y lo muestra con pywebview.
Si la ventana nativa no está disponible, usa el navegador.
"""
import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

# En apps sin consola (Windows --windowed) stdout/stderr son None: redirigir a un log
if sys.stdout is None or sys.stderr is None:
    log_dir = Path.home() / "EstudioVideoIA"
    log_dir.mkdir(parents=True, exist_ok=True)
    log = open(log_dir / "registro.log", "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stdout or log
    sys.stderr = sys.stderr or log

import uvicorn  # noqa: E402

from app import app  # noqa: E402


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main():
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.1)
    url = f"http://127.0.0.1:{port}"
    print("Estudio Video IA en", url, flush=True)
    try:
        import webview
        webview.create_window("Estudio Video IA", url, width=1440, height=920, min_size=(1000, 700))
        webview.start()
    except Exception as e:
        print("Ventana nativa no disponible, abriendo navegador:", e)
        webbrowser.open(url)
        try:
            while t.is_alive():
                time.sleep(1)
        except KeyboardInterrupt:
            pass
    server.should_exit = True


if __name__ == "__main__":
    main()
