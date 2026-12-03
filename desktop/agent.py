#!/usr/bin/env python3
"""Agente local da Sol AI Desktop: API limitada ao próprio computador."""

from __future__ import annotations
import base64
import json
import os
import pty
import secrets
import select
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
WEB = Path(__file__).resolve().parent / "web"
CHAT_SCRIPT = ROOT / "chat.py"
CHECKPOINT = ROOT / "models" / "sol-nano-a-ie-v5.pt"
HOST = "127.0.0.1"
PORT = int(os.environ.get("SOL_DESKTOP_PORT", "8765"))
MAX_BODY = 16_384
PROMPT = "Você: ".encode("utf-8")


class ChatBridge:
    """Mantém o chat de terminal existente em um pseudo-terminal."""

    def __init__(self):
        self.process = None
        self.master_fd = None
        self.lock = threading.Lock()
        self.ready = False

    def _read_until_prompt(self, timeout):
        collected = bytearray()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.process is None or self.process.poll() is not None:
                raise RuntimeError("O processo do chat Sol AI foi encerrado.")
            readable, _, _ = select.select(
                [self.master_fd], [], [], min(0.25, max(0.05, deadline - time.monotonic()))
            )
            if not readable:
                continue
            try:
                chunk = os.read(self.master_fd, 4096)
            except OSError as exc:
                raise RuntimeError("A conexão com o chat foi fechada.") from exc
            if not chunk:
                raise RuntimeError("O chat Sol AI não enviou resposta.")
            collected.extend(chunk)
            position = collected.find(PROMPT)
            if position >= 0:
                return bytes(collected[:position])
        raise TimeoutError("A Sol demorou demais para responder. Tente novamente.")

    def start(self):
        if self.ready and self.process and self.process.poll() is None:
            return
        if not CHAT_SCRIPT.exists():
            raise RuntimeError("chat.py não foi encontrado na raiz do projeto.")
        if not CHECKPOINT.exists():
            raise RuntimeError(
                "Modelo não encontrado. Treine a Sol primeiro com train.py. "
                "Checkpoint esperado: models/sol-nano-a-ie-v5.pt."
            )

        master, slave = pty.openpty()
        import termios
        attrs = termios.tcgetattr(slave)
        attrs[3] &= ~termios.ECHO
        termios.tcsetattr(slave, termios.TCSANOW, attrs)

        self.process = subprocess.Popen(
            [sys.executable, str(CHAT_SCRIPT)],
            cwd=ROOT, stdin=slave, stdout=slave, stderr=slave,
            close_fds=True, start_new_session=True
        )
        os.close(slave)
        self.master_fd = master
        self._read_until_prompt(timeout=180)
        self.ready = True

    def ask(self, message):
        with self.lock:
            self.start()
            os.write(self.master_fd, (message.replace("\x00", "") + "\n").encode("utf-8"))
            output = self._read_until_prompt(timeout=180).decode("utf-8", errors="replace")
            marker = "Sol AI:"
            index = output.rfind(marker)
            if index >= 0:
                output = output[index + len(marker):]
            return output.strip() or "A Sol não retornou texto nesta mensagem."

    def close(self):
        with self.lock:
            if self.process and self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self.process.kill()
            if self.master_fd is not None:
                try:
                    os.close(self.master_fd)
                except OSError:
                    pass
                self.master_fd = None
            self.ready = False


CHAT = ChatBridge()
TOKEN = secrets.token_urlsafe(32)


def capture_screen():
    """Captura somente após solicitação explícita do usuário na interface."""
    grim = shutil.which("grim")
    if grim:
        result = subprocess.run(
            [grim, "-"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=20, check=False
        )
        if result.returncode == 0 and result.stdout:
            return result.stdout
        detail = result.stderr.decode("utf-8", errors="replace")[-500:]
        raise RuntimeError("grim não conseguiu capturar a tela: " + detail)

    spectacle = shutil.which("spectacle")
    if spectacle:
        with tempfile.TemporaryDirectory(prefix="sol-desktop-") as folder:
            output = Path(folder) / "screen.png"
            result = subprocess.run(
                [spectacle, "-b", "-n", "-o", str(output)],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                timeout=25, check=False
            )
            if result.returncode == 0 and output.exists():
                return output.read_bytes()
            detail = result.stderr.decode("utf-8", errors="replace")[-500:]
            raise RuntimeError("Spectacle não conseguiu capturar a tela: " + detail)

    raise RuntimeError(
        "Não encontrei grim nem spectacle. Instale o KDE Spectacle e tente novamente."
    )


class Handler(BaseHTTPRequestHandler):
    server_version = "SolDesktop/0.1"

    def log_message(self, fmt, *args):
        print("[Sol Desktop] " + (fmt % args), flush=True)

    def send_json(self, status, payload):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def authorized(self):
        host = self.headers.get("Host", "")
        if not (host.startswith("127.0.0.1:") or host.startswith("localhost:")):
            return False
        origin = self.headers.get("Origin")
        if origin and not origin.startswith(("http://127.0.0.1:", "http://localhost:")):
            return False
        return secrets.compare_digest(
            self.headers.get("Authorization", ""), "Bearer " + TOKEN
        )

    def read_body(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length < 0 or length > MAX_BODY:
            raise ValueError("A solicitação excedeu o limite permitido.")
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8") or "{}")

    def static_file(self, filename, content_type):
        target = WEB / filename
        if not target.is_file():
            self.send_error(404)
            return
        data = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; connect-src 'self'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            supplied = parse_qs(urlparse(self.path).query).get("token", [""])[0]
            if not secrets.compare_digest(supplied, TOKEN):
                self.send_error(403, "Token local inválido.")
                return
            return self.static_file("index.html", "text/html; charset=utf-8")
        if path == "/style.css":
            return self.static_file("style.css", "text/css; charset=utf-8")
        if path == "/app.js":
            return self.static_file("app.js", "text/javascript; charset=utf-8")
        if path == "/api/status":
            if not self.authorized():
                return self.send_json(401, {"error": "Não autorizado."})
            return self.send_json(200, {
                "name": "Sol AI Desktop", "version": "0.1.0",
                "python": sys.version.split()[0], "chat_script": CHAT_SCRIPT.exists(),
                "model_available": CHECKPOINT.exists(),
                "chat_running": bool(CHAT.process and CHAT.process.poll() is None),
                "screen_capture": bool(shutil.which("grim") or shutil.which("spectacle")),
                "host": HOST
            })
        self.send_error(404)

    def do_POST(self):
        if not self.authorized():
            return self.send_json(401, {"error": "Não autorizado."})
        path = urlparse(self.path).path
        try:
            if path == "/api/chat":
                message = str(self.read_body().get("message", "")).strip()
                if not message:
                    return self.send_json(400, {"error": "Escreva uma mensagem."})
                if len(message) > 2000:
                    return self.send_json(400, {"error": "Limite de 2.000 caracteres."})
                return self.send_json(200, {"reply": CHAT.ask(message)})
            if path == "/api/screen":
                image = capture_screen()
                return self.send_json(200, {
                    "mime": "image/png",
                    "image": base64.b64encode(image).decode("ascii")
                })
            if path == "/api/shutdown":
                self.send_json(200, {"ok": True})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
            return self.send_json(404, {"error": "Rota não encontrada."})
        except TimeoutError as error:
            return self.send_json(504, {"error": str(error)})
        except Exception as error:
            return self.send_json(500, {"error": str(error)[:1000]})

    def do_OPTIONS(self):
        self.send_error(405)


def main():
    if not WEB.is_dir():
        raise SystemExit("Pasta desktop/web não encontrada.")
    try:
        server = ThreadingHTTPServer((HOST, PORT), Handler)
    except OSError:
        # If the default port is occupied, let Linux choose an available local port.
        server = ThreadingHTTPServer((HOST, 0), Handler)
    server.daemon_threads = True
    print(f"SOL_DESKTOP_READY|http://{HOST}:{server.server_port}/?token={TOKEN}", flush=True)
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        CHAT.close()
        server.server_close()


if __name__ == "__main__":
    main()
