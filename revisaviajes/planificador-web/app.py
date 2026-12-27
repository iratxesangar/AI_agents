"""Servidor local de RevisaViajes. Solo requiere Python 3.10 o posterior."""
import hashlib
import hmac
import json
import os
import secrets
import ssl
import sys
import time
import webbrowser
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from research import ASSESSMENT_PROMPT, investigate
from routes import propose
from services import compare, preflight

ROOT = Path(__file__).resolve().parent
SIGNING_KEY = secrets.token_bytes(32)
FIELDS = ("destino", "fechas", "origen", "viajeros", "presupuesto", "preferencias", "llegada", "salida", "ritmo")
ACTIONS = {"investigar", "proponer", "ajustar", "servicios"}
DEFAULT_MODEL = "gemini-3.5-flash-lite"
ATTEMPTS = 3
# Solo --con-busqueda permite llamar a los proveedores y gastar cuota.
providers_enabled = False
DISABLED = ("Las consultas a Gemini y Tavily están desactivadas para no gastar cuota. "
            "Para activarlas, detén el servidor y ejecuta python3 app.py --con-busqueda.")
MAX_WAIT = 60

def env_entry(line):
    key, sep, value = line.strip().removeprefix("export ").partition("=")
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    return (key.strip(), value) if sep else ("", "")

def config(name, default=""):
    if os.environ.get(name):
        return os.environ[name]
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            key, value = env_entry(line)
            if key == name and value:
                return value
    return default

def signature(sheet, route):
    raw = json.dumps([sheet, route], sort_keys=True, ensure_ascii=False).encode()
    return hmac.new(SIGNING_KEY, raw, hashlib.sha256).hexdigest()

def retry_delay(exc, body, attempt):
    """Espera pedida por el proveedor o, si no la indica, una espera corta creciente."""
    requested = exc.headers.get("Retry-After") if exc.headers else None
    details = body.get("error", {}).get("details", []) if isinstance(body.get("error"), dict) else []
    for detail in details:
        if isinstance(detail, dict) and detail.get("retryDelay"):
            requested = str(detail["retryDelay"]).removesuffix("s")
    try:
        return max(0.0, float(requested))
    except (TypeError, ValueError):
        return 3.0 * (attempt + 1)

def error_message(code, raw, provider):
    if code in (401, 403) or "API_KEY_INVALID" in raw:
        return (f"{provider} no acepta la clave. Cópiala de nuevo con "
                "python3 app.py --configurar --con-busqueda.")
    if code == 404 and provider == "Gemini":
        return f"Gemini no ofrece ese modelo a tu cuenta. Prueba GEMINI_MODEL={DEFAULT_MODEL} en el archivo .env."
    if code in (432, 433):
        return "Se han agotado los créditos gratuitos de Tavily o el límite de la clave. Revisa el consumo en app.tavily.com."
    if code == 429:
        if "PerDay" in raw:
            return f"Se ha agotado la cuota gratuita diaria de {provider}. Inténtalo mañana."
        return f"{provider} ha limitado las consultas. Espera unos minutos e inténtalo de nuevo."
    if code >= 500:
        return f"{provider} no está disponible en este momento (error {code}). Inténtalo más tarde."
    return f"{provider} rechazó la consulta con error {code}."

def post(url, payload, headers, provider, timeout=45):
    if not providers_enabled:
        raise ValueError(DISABLED)
    req = Request(url, json.dumps(payload).encode(), {
        "Content-Type": "application/json", **headers,
    })
    for attempt in range(ATTEMPTS):
        last = attempt == ATTEMPTS - 1
        try:
            with urlopen(req, timeout=timeout) as response:
                return json.load(response)
        except HTTPError as exc:
            raw = exc.read().decode("utf-8", "replace")
            try:
                body = json.loads(raw)
            except json.JSONDecodeError:
                body = {}
            delay = retry_delay(exc, body if isinstance(body, dict) else {}, attempt)
            temporary = exc.code in (500, 502, 503, 504) or exc.code == 429 and "PerDay" not in raw
            if last or not temporary or delay > MAX_WAIT:
                raise ValueError(error_message(exc.code, raw, provider)) from None
            time.sleep(delay)
        except json.JSONDecodeError:
            raise ValueError(f"{provider} devolvió una respuesta ilegible. Inténtalo de nuevo.") from None
        except TimeoutError:
            raise ValueError(f"{provider} ha tardado demasiado en responder. Inténtalo de nuevo.") from None
        except (OSError, HTTPException) as exc:
            if isinstance(getattr(exc, "reason", exc), ssl.SSLCertVerificationError):
                raise ValueError("Python no puede verificar los certificados de seguridad de este equipo. Si instalaste "
                                 "Python desde python.org, ejecuta «Install Certificates.command» en su carpeta.") from None
            if last:
                raise ValueError(f"No se pudo conectar con {provider}. Revisa tu conexión a internet.") from None
            time.sleep(attempt + 1)

def search(query, domains=()):
    response = post("https://api.tavily.com/search", {
        "query": query[:390], "search_depth": "basic", "max_results": 5,
        "include_published_date": True, **({"include_domains": list(domains)} if domains else {}),
    }, {"Authorization": "Bearer " + config("TAVILY_API_KEY")}, "Tavily")
    sources = []
    for item in response.get("results", []):
        url = item.get("url", "")
        parsed = urlsplit(url)
        if parsed.scheme in ("http", "https") and parsed.hostname:
            sources.append({"url": url, "title": item.get("title") or url,
                            "excerpt": (item.get("content") or "")[:1300],
                            "published": item.get("published_date") or ""})
    return sources

def gemini(instructions, payload, structured=False):
    model = config("GEMINI_MODEL", DEFAULT_MODEL)
    if not model or not all(c.isascii() and (c.isalnum() or c in "-_.") for c in model):
        raise ValueError("GEMINI_MODEL no es válido.")
    result = post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", {
        "systemInstruction": {"parts": [{"text": instructions}]},
        "contents": [{"parts": [{"text": json.dumps(payload, ensure_ascii=False)}]}],
        "generationConfig": {
            "maxOutputTokens": 32000 if structured else 2800,
            **({"responseMimeType": "application/json"} if structured else {}),
        },
    }, {"x-goog-api-key": config("GEMINI_API_KEY")}, "Gemini", timeout=180)
    candidates = result.get("candidates", [])
    if candidates and candidates[0].get("finishReason") == "MAX_TOKENS":
        raise ValueError("La respuesta de Gemini es demasiado larga y llegó cortada. Acota el destino o las preferencias.")
    parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
    answer = "\n".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
    if not answer:
        raise ValueError("Gemini no devolvió una respuesta utilizable.")
    return answer

def assess_research(sheet, options, sources, gaps):
    result = gemini(ASSESSMENT_PROMPT, {
        "ficha": sheet,
        "opciones_existentes": [option["nombre"] + " — " + option["zona"] for option in options],
        "lagunas_previas": gaps,
        "fuentes": [{"numero": number, **item} for number, item in enumerate(sources, 1)],
    }, structured=True)
    try:
        assessment = json.loads(result)
    except json.JSONDecodeError:
        raise ValueError("Gemini devolvió una evaluación incompleta. Intenta repetir la investigación.") from None
    if not isinstance(assessment, dict):
        raise ValueError("Gemini devolvió una evaluación no válida.")
    return assessment


def handle(data, today=None):
    action = data.get("action")
    raw_sheet = data.get("sheet", {})
    sheet = {field: str(raw_sheet.get(field, "")).strip()[:1200] for field in FIELDS}
    route = str(data.get("route", "")).strip()[:14000]
    note = str(data.get("note", "")).strip()[:2500]
    if action == "aceptar":
        if not route:
            raise ValueError("Guarda una ruta antes de aceptarla.")
        return {"token": signature(sheet, route)}
    if action not in ACTIONS:
        raise ValueError("Acción desconocida.")
    if action != "servicios" and not all(sheet[field] for field in FIELDS[:4]):
        raise ValueError("Completa el destino, las fechas o duración, el origen y los viajeros.")
    if action == "servicios" and (not route or not hmac.compare_digest(
        signature(sheet, route), str(data.get("token", ""))
    )):
        raise ValueError("Acepta explícitamente esta versión de la ruta antes de buscar servicios.")
    if action == "servicios":
        needed, _ = preflight(sheet, data.get("service_details"))
        if needed:
            return {"missing": needed}
    if action == "ajustar" and (not route or not note):
        raise ValueError("Guarda la ruta y escribe qué quieres cambiar.")
    if not providers_enabled:
        raise ValueError(DISABLED)
    if not config("GEMINI_API_KEY"):
        raise ValueError("Falta la clave de Gemini. Detén el servidor y ejecuta python3 app.py --configurar --con-busqueda.")
    if action in ("investigar", "servicios") and not config("TAVILY_API_KEY"):
        raise ValueError("Falta la clave de Tavily. Detén el servidor y ejecuta python3 app.py --configurar --con-busqueda.")
    if action == "investigar":
        return investigate(sheet, search, assess_research, today)
    if action in ("proponer", "ajustar"):
        return propose(sheet, data.get("research"), gemini,
                       current=route if action == "ajustar" else "",
                       comment=note if action == "ajustar" else "",
                       decisions=data.get("decisions") if action == "ajustar" else None)
    return compare(sheet, route, data.get("service_details"), search, gemini)

class Handler(BaseHTTPRequestHandler):
    def respond(self, status, content, mime):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(content)

    def send_json(self, status, value):
        self.respond(status, json.dumps(value).encode(), "application/json")

    def local_host(self):
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def do_GET(self):
        if not self.local_host():
            return self.send_json(403, {"error": "Abre la dirección local indicada."})
        if self.path == "/api/status":
            return self.send_json(200, {"model": providers_enabled and bool(config("GEMINI_API_KEY")),
                                        "search": providers_enabled and bool(config("TAVILY_API_KEY")),
                                        "enabled": providers_enabled})
        files = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
                 "/style.css": ("style.css", "text/css"),
                 "/workflow.js": ("workflow.js", "text/javascript")}
        if self.path not in files:
            return self.send_error(404)
        name, mime = files[self.path]
        self.respond(200, (ROOT / "web" / name).read_bytes(), mime + "; charset=utf-8")

    def do_POST(self):
        origin = f"http://127.0.0.1:{self.server.server_port}"
        if (self.path != "/api/action" or not self.local_host()
                or self.headers.get("Origin", origin) != origin
                or self.headers.get_content_type() != "application/json"):
            return self.send_json(403, {"error": "Solicitud local no válida."})
        try:
            count = int(self.headers.get("Content-Length", 0))
            if not 0 < count <= 300_000:
                raise ValueError("Tamaño de solicitud no válido.")
            data = json.loads(self.rfile.read(count))
            if not isinstance(data, dict) or not isinstance(data.get("sheet", {}), dict):
                raise ValueError("La ficha no es válida.")
            self.send_json(200, handle(data))
        except ValueError as exc:
            self.send_json(400, {"error": str(exc)})

def main(args):
    global providers_enabled
    providers_enabled = "--con-busqueda" in args
    if "--configurar" in args or "--comprobar" in args:
        import configurar
        correct = configurar.configure() if "--configurar" in args else configurar.check()
        if "--comprobar" in args or not correct:
            return 0 if correct else 1
        print()
    port = int(os.getenv("REVISA_PORT", "8765"))
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError:
        print(f"El puerto {port} ya está en uso. Si RevisaViajes sigue abierto en otra terminal, "
              f"recarga http://127.0.0.1:{port} o ciérralo con Ctrl+C y vuelve a intentarlo.")
        return 1
    with server:
        url = f"http://127.0.0.1:{server.server_port}"
        print(f"RevisaViajes: {url} · Ctrl+C para cerrar", flush=True)
        print("Consultas a Gemini y Tavily: " + ("activadas, gastan cuota." if providers_enabled
              else "desactivadas. Se activan con --con-busqueda."), flush=True)
        if "--no-browser" not in args:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nServidor detenido.")
    return 0

if __name__ == "__main__":
    # configurar.py importa este módulo por su nombre.
    sys.modules["app"] = sys.modules[__name__]
    sys.exit(main(sys.argv[1:]))
