"""Temporary Windows sandbox registration and webhook session."""

import html
import json
import os
import re
import secrets
import socket
import subprocess
import threading
import time
from pathlib import Path

import httpx
import jwt
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import Receive, Scope, Send

from automaintainer.github import GitHub, Settings
from automaintainer.webhook import create_app
from automaintainer.webhook_analysis import recent, start_worker

REPO = "SrCastaman/AutoMaintainer-Sandbox"
LOCAL = "http://127.0.0.1:8766"
READ = {"issues": "read", "pull_requests": "read", "metadata": "read"}
ROUTE = "/webhooks/github"


class Session:
    def __init__(self, folder: Path, url: str, transport: httpx.BaseTransport | None = None):
        self.folder = folder
        self.ci_checkout = os.getenv("AM_CI_CHECKOUT") or None
        self.url = url
        self.transport = transport
        self.info = folder / "registration.json"
        self.key = folder / "app.pem"
        self.state = secrets.token_hex(32)
        self.csrf = secrets.token_hex(32)
        self.lock = threading.Lock()
        self.receiver: FastAPI | None = None
        self.last = "Sin entregas verificadas"
        self.setup = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        self.setup.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])
        self.setup.get("/")(lambda: self.page())
        self.setup.get("/callback")(self.callback)
        self.setup.post("/verify")(self.verify)
        self.setup.post("/stop")(self.stop)
        self.done = threading.Event()
        self.worker_stop = threading.Event()
        self.marker = secrets.token_hex(24)
        self.ready = False

    def probe(self) -> bool:
        try:
            with httpx.Client(transport=self.transport, trust_env=False, timeout=6) as client:
                result = client.post(self.url, content=b"")
            return result.status_code == 503 and result.headers.get("x-am-session") == self.marker
        except httpx.HTTPError:
            return False

    def monitor(self) -> None:
        while not self.done.is_set() and not self.receiver:
            self.ready = self.probe()
            self.done.wait(20 if not self.ready else 60)

    def page(self, message: str = "") -> HTMLResponse:
        if not self.ready and not self.receiver:
            body = "<p>Esperando conexión. Se comprueba automáticamente la ruta HTTPS cada 20 segundos. Actualiza el estado para continuar.</p>"
        elif self.info.exists():
            slug = json.loads(self.info.read_bytes())["slug"]
            body = f"""<p>Comprueba en <a target="_blank" rel="noreferrer" href="https://github.com/settings/apps/{slug}">la configuración de GitHub</a> que Webhook URL coincide con la dirección de esta sesión.</p>
            <a target="_blank" rel="noreferrer" href="https://github.com/apps/{slug}/installations/new">Instalar solo en AutoMaintainer-Sandbox</a>
            <form method="post" action="/verify?nonce={self.csrf}"><button>Verificar instalación y activar receptor</button></form>"""
        else:
            manifest = {
                "name": "AM-Sandbox-" + self.state[:10],
                "url": "https://github.com/SrCastaman/AutoMaintainer",
                "public": False,
                "hook_attributes": {"url": self.url, "active": True},
                "redirect_url": LOCAL + "/callback",
                "default_permissions": {
                    "issues": "read",
                    "pull_requests": "read",
                    **({"actions": "read"} if self.ci_checkout else {}),
                },
                "default_events": ["issues", "issue_comment", "pull_request"]
                + (["workflow_job"] if self.ci_checkout else []),
            }
            extra = (
                " También solicita lectura de Actions para recibir avisos de CI."
                if self.ci_checkout
                else ""
            )
            body = f"""<p>Entra en GitHub como SrCastaman. La App privada solicita lectura de incidencias, PR y metadatos.{extra}</p>
            <form method="post" action="https://github.com/settings/apps/new?state={self.state}"><input type="hidden" name="manifest" value="{html.escape(json.dumps(manifest))}"><button>Registrar App privada en GitHub</button></form>"""
        results = "".join(
            f"<li>#{int(n)} · {html.escape(state)} · {html.escape(kind)} · {html.escape(decision)} · {int(tokens)} tokens</li>"
            for n, state, kind, decision, tokens in recent(self.folder / "sandbox.db")
        )
        return HTMLResponse(
            f"""<!doctype html><meta charset=utf-8><title>AutoMaintainer · Sandbox</title>
        <style>body{{font:18px/1.6 system-ui;max-width:680px;margin:6vh auto;padding:20px;color:#123047}}button{{background:#075957;color:white;padding:14px;border:0;border-radius:8px;cursor:pointer;margin-top:16px}}code{{overflow-wrap:anywhere}}</style>
        <h1>GitHub · Sandbox</h1><b>{html.escape(message)}</b><p>{"HTTPS verificado" if self.ready else "Comprobando el túnel"}</p><code>{html.escape(self.url) if self.ready else ""}</code>{body}
        <p>Receptor {"activo" if self.receiver else "en espera"} · {self.last}</p><a href="/">Actualizar estado</a>
        <h2>Ollama · Qwen 2.5 7B</h2><ul>{results}</ul><form method="post" action="/stop?nonce={self.csrf}"><button>Cerrar túnel y asistente</button></form>""",
            headers={
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; form-action 'self' https://github.com",
            },
        )

    def callback(self, code: str, state: str) -> Response:
        with self.lock:
            if (
                self.info.exists()
                or not secrets.compare_digest(state.encode(), self.state.encode())
                or not re.fullmatch("[a-zA-Z0-9_-]{1,256}", code)
            ):
                return Response(status_code=403)
            self.state = secrets.token_hex(32)
            try:
                with httpx.Client(transport=self.transport, trust_env=False, timeout=12) as client:
                    data = (
                        client.post(f"https://api.github.com/app-manifests/{code}/conversions")
                        .raise_for_status()
                        .json()
                    )
                if (
                    data["owner"]["login"].lower() != "srcastaman"
                    or not re.fullmatch("[a-zA-Z0-9_-]+", data["slug"])
                    or len(data["webhook_secret"]) < 16
                ):
                    return Response(status_code=403)
                with self.key.open("xb") as f:
                    f.write(data["pem"].encode())
                with self.info.open("x") as out:
                    json.dump({k: data[k] for k in ("id", "slug", "webhook_secret")}, out)
            except Exception:
                return self.page(
                    "No se pudo completar el registro. Revisa tus Apps en GitHub antes de repetir."
                )
            return Response(
                status_code=303, headers={"Location": "/", "Referrer-Policy": "no-referrer"}
            )

    def verify(self, nonce: str) -> Response:
        if nonce != self.csrf:
            return Response(status_code=403)
        self.worker_stop.set()
        self.receiver = None
        try:
            d = json.loads(self.info.read_bytes())
            now = int(time.time())
            signed = jwt.encode(
                {"iat": now - 60, "exp": now + 540, "iss": str(d["id"])},
                self.key.read_bytes(),
                algorithm="RS256",
            )
            with httpx.Client(transport=self.transport, trust_env=False, timeout=10) as client:
                i = (
                    client.get(
                        f"https://api.github.com/repos/{REPO}/installation",
                        headers={"Authorization": "Bearer " + signed},
                    )
                    .raise_for_status()
                    .json()
                )
            if (
                i["app_id"] != d["id"]
                or i["repository_selection"] != "selected"
                or i["permissions"] != (dict(READ, actions="read") if self.ci_checkout else READ)
                or i.get("suspended_at")
            ):
                return self.page("Revisa los permisos y la selección de repositorios.")
            config = Settings.model_validate(
                {
                    "app_id": d["id"],
                    "installation_id": i["id"],
                    "repository_id": 1518286573,
                    "repository": REPO,
                    "private_key": self.key,
                    "webhook_secret": d["webhook_secret"],
                    "database": self.folder / "sandbox.db",
                    "webhook_ollama": True,
                    "ci_checkout": self.ci_checkout,
                    "auto_analyze": True,
                }
            )
            api = GitHub(config, self.transport)
            if api.request("/repos/" + REPO, api.authenticate())["id"] != config.repository_id:
                return Response(status_code=403)
            self.receiver = create_app(config, self.transport)
            self.worker_stop = start_worker(api)
            return self.page(
                "Instalación verificada. Reenvía una entrega desde Advanced → Recent Deliveries."
            )
        except Exception:
            return self.page(
                "Instalación sin verificar. Comprueba la cuenta, el Sandbox y la conexión."
            )

    def stop(self, nonce: str) -> Response:
        if nonce != self.csrf:
            return Response(status_code=403)
        self.worker_stop.set()
        self.done.set()
        return Response("Cerrando la sesión local.")

    async def public(self, scope: Scope, receive: Receive, send: Send) -> None:
        receiver = self.receiver
        if scope["type"] != "http":
            return
        if scope["path"] != ROUTE or scope["method"] != "POST":
            await Response(status_code=404)(scope, receive, send)
            return
        if not receiver:
            await Response(
                status_code=503, headers={"X-AM-Session": self.marker, "Cache-Control": "no-store"}
            )(scope, receive, send)
            return
        event = Request(scope).headers.get("x-github-event", "")

        async def record(msg: dict) -> None:
            if (
                msg["type"] == "http.response.start"
                and msg["status"] == 200
                and event
                in {
                    "ping",
                    "installation",
                    "issues",
                    "issue_comment",
                    "pull_request",
                    "workflow_job",
                }
            ):
                self.last = "Firma válida · " + event + " · " + time.strftime("%H:%M:%S")
            await send(msg)

        await receiver(scope, receive, record)


def ngrok_url(line: bytes) -> str | None:
    try:
        record = json.loads(line)
    except ValueError:
        return None
    if not isinstance(record, dict) or record.get("msg") != "started tunnel":
        return None
    url = record.get("url")
    if isinstance(url, str) and re.fullmatch(
        r"https://[a-zA-Z0-9-]+\.(?:ngrok-free\.(?:app|dev)|ngrok\.(?:app|dev|io))", url
    ):
        return url
    return None


def launch_agent(folder: Path, port: int, token: str) -> tuple[subprocess.Popen[bytes], str]:
    import queue

    binary = Path(os.environ["LOCALAPPDATA"]) / "Microsoft/WindowsApps/ngrok.exe"
    config = folder / "ngrok-session.yml"
    config.write_text('version: "2"\nweb_addr: false\n', encoding="utf8")
    status = folder / "ngrok-status.txt"
    status.write_text("STARTING", encoding="ascii")
    child = subprocess.Popen(
        [
            str(binary),
            "http",
            f"http://127.0.0.1:{port}",
            "--inspect=false",
            "--log=stdout",
            "--log-format=json",
            "--config",
            str(config),
        ],
        env={**os.environ, "NGROK_AUTHTOKEN": token},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    result: queue.Queue[str | None] = queue.Queue()

    def read_url() -> None:
        assert child.stdout
        with child.stdout:
            for line in child.stdout:
                code = re.search(rb"\bERR_NGROK_[0-9]{1,6}\b", line)
                if code:
                    status.write_bytes(code[0])
                url = ngrok_url(line)
                if url:
                    status.write_text("CONNECTED", encoding="ascii")
                    result.put(url)
        result.put(None)

    threading.Thread(target=read_url, daemon=True).start()
    try:
        try:
            url = result.get(timeout=60)
        except queue.Empty:
            status.write_text("TIMEOUT", encoding="ascii")
            raise
        if not url:
            raise RuntimeError("ngrok unavailable")
        return child, url
    except BaseException:
        child.terminate()
        child.wait(timeout=10)
        raise


def prompt_token() -> str:
    from tkinter import Tk, simpledialog

    root = Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        return (
            simpledialog.askstring(
                "AutoMaintainer · ngrok",
                "Pega solo tu Authtoken de ngrok para esta sesión.\nNo se guardará en disco. Pulsa Cancelar para salir.",
                show="*",
                parent=root,
            )
            or ""
        ).strip()
    finally:
        root.destroy()


def local_server(app: object, local_port: int) -> uvicorn.Server:
    return uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=local_port,
            interface="asgi3",
            proxy_headers=False,
            access_log=False,
            log_config=None,  # pythonw has no console streams for Uvicorn's formatter.
            lifespan="off",
            log_level="critical",
            ws="none",
            limit_concurrency=20,
        )
    )


def main() -> None:
    folder = Path(os.environ["LOCALAPPDATA"]) / "AutoMaintainer" / "sandbox-app"
    folder.mkdir(parents=True, exist_ok=True)
    user = subprocess.check_output(["whoami"], text=True).strip()
    subprocess.run(
        ["icacls", str(folder), "/inheritance:r", "/grant:r", user + ":(OI)(CI)F"], check=True
    )
    token = os.environ.get("NGROK_AUTHTOKEN") or prompt_token()
    if not token:
        return
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        child, url = launch_agent(folder, port, token)
        del token
        try:
            status = folder / "ngrok-status.txt"
            status.write_text("LOCAL_STARTING", encoding="ascii")
            session = Session(folder, url + ROUTE)
            servers = []
            for app, local_port in [(session.public, port), (session.setup, 8766)]:
                server = local_server(app, local_port)
                servers.append(server)
                threading.Thread(
                    target=server.run, args=([sock] if local_port == port else None,), daemon=True
                ).start()
            threading.Thread(target=session.monitor, daemon=True).start()
            for tick in range(3600):
                if tick == 2 and all(s.started for s in servers):
                    import webbrowser

                    status.write_text("LOCAL_READY", encoding="ascii")
                    try:
                        webbrowser.open(LOCAL)
                    except (OSError, webbrowser.Error):
                        pass
                if tick > 3 and not all(s.started for s in servers):
                    raise RuntimeError("Local startup failed")
                if session.done.wait(1) or child.poll() is not None:
                    break
        finally:
            child.terminate()
            child.wait(timeout=10)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        from tkinter import messagebox

        path = (
            Path(os.environ["LOCALAPPDATA"]) / "AutoMaintainer" / "sandbox-app" / "ngrok-status.txt"
        )
        code = path.read_text(encoding="ascii") if path.is_file() else ""
        if code in {"LOCAL_STARTING", "LOCAL_READY", "CONNECTED"}:
            messagebox.showerror(
                "AutoMaintainer",
                "ngrok conectó. Falló el asistente local. Comprueba si el puerto 8766 está ocupado.",
            )
            raise SystemExit(1) from None
        if not re.fullmatch("ERR_NGROK_[0-9]{1,6}|TIMEOUT", code):
            code = ""
        messagebox.showerror(
            "AutoMaintainer",
            f"No se pudo iniciar ngrok. {code} Revisa el Authtoken, la conexión y si ya tienes otra sesión activa.",
        )
        raise SystemExit(1) from None
