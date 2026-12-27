"""Proveedores simulados en la capa de red.

Se sustituye `app.urlopen`, no las funciones `search` y `gemini`. Así cada caso
recorre el código real de reintentos, filtrado de URLs, recorte de extractos y
lectura del sobre de respuesta.
"""
import email.message
import io
import json
import socket
from contextlib import contextmanager
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlsplit


class LlamadaNoPrevista(AssertionError):
    """No hereda de ValueError ni de OSError para que la aplicación no la oculte."""


class Proveedores:
    def __init__(self, buscador, modelo, catalogo=None):
        self.catalogo = catalogo or {}
        self.colas = {"tavily": self._expandir(buscador), "gemini": self._expandir(modelo)}
        self.peticiones = {"tavily": [], "gemini": []}

    @staticmethod
    def _expandir(turnos):
        return [turno for turno in turnos for _ in range(turno.veces)]

    def urlopen(self, request, timeout=None):
        host = urlsplit(request.full_url).hostname
        name = {"api.tavily.com": "tavily", "generativelanguage.googleapis.com": "gemini"}.get(host)
        if not name:
            raise LlamadaNoPrevista(f"Host no simulado: {host}")
        self.peticiones[name].append(json.loads(request.data))
        if not self.colas[name]:
            if name == "tavily":  # una búsqueda sin preparar equivale a «sin resultados»
                return self._json({"results": []})
            raise LlamadaNoPrevista("El caso no prepara tantas respuestas del modelo")
        turno = self.colas[name].pop(0)
        if turno.timeout:
            raise TimeoutError
        if turno.http:
            raise HTTPError(request.full_url, turno.http, "simulado", email.message.Message(),
                            io.BytesIO(json.dumps(turno.cuerpo).encode()))
        if name == "tavily":
            if turno.resultados is None:
                raise LlamadaNoPrevista("Turno de modelo en la cola del buscador")
            return self._json({"results": [self.catalogo[item] if isinstance(item, str) else item
                                           for item in turno.resultados]})
        if turno.resultados is not None:
            raise LlamadaNoPrevista("Turno de búsqueda en la cola del modelo")
        text = turno.texto if turno.texto is not None else json.dumps(turno.respuesta, ensure_ascii=False)
        return self._json({"candidates": [{"content": {"parts": [{"text": text}]}}]})

    @staticmethod
    def _json(value):
        return io.BytesIO(json.dumps(value).encode())


@contextmanager
def sin_red():
    """Corta cualquier conexión real y anota el intento."""
    intentos = []

    def bloquear(*args, **kwargs):
        intentos.append("conexión")
        raise LlamadaNoPrevista("La evaluación intentó abrir una conexión real")

    with patch.object(socket, "create_connection", bloquear), \
            patch.object(socket.socket, "connect", bloquear), \
            patch.object(socket.socket, "connect_ex", bloquear), \
            patch.object(socket, "getaddrinfo", bloquear):
        yield intentos
