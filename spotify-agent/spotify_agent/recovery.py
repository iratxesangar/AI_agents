"""Clasificación de escrituras MCP y bloqueo conservador por ejecución.

No consulta Spotify, no autentica por sí mismo y no guarda credenciales.
El llamador debe verificar destinos, catálogo, paginación y límites antes
de pasar la operación de escritura. No contiene ningún reintento automático.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
import json
from typing import Any


class Outcome(str, Enum):
    CONFIRMED = "confirmed"
    AUTH_REQUIRED = "auth_required"
    RATE_LIMITED = "rate_limited"
    REJECTED = "rejected"
    UNCERTAIN = "uncertain"
    BLOCKED = "blocked"


@dataclass(frozen=True)
class AuthRequest:
    # Los identificadores de conexión no deben terminar en logs ni ejemplos.
    connector_id: str = field(repr=False)
    target_link_id: str = field(repr=False)
    requested_scopes: tuple[str, ...] | None = field(default=None, repr=False)
    has_scopes: bool = field(default=False, repr=False)

    def tool_arguments(self) -> dict[str, Any]:
        """Solo para request_connector_auth; conserva los valores del proveedor."""
        args: dict[str, Any] = {
            "connector_id": self.connector_id,
            "target_link_id": self.target_link_id,
        }
        if self.has_scopes:
            args["requested_scopes"] = (
                list(self.requested_scopes) if self.requested_scopes is not None else None
            )
        return args


@dataclass(frozen=True)
class Decision:
    outcome: Outcome
    error_code: str | None = None
    auth_request: AuthRequest | None = field(default=None, repr=False)


AUTH_CODES = {"UNAUTHORIZED", "AUTHENTICATION_REQUIRED", "UNAUTHENTICATED_ROUTE_ACCESS"}
REJECTED_CODES = {"NOT_FOUND", "NOT_PERMITTED", "INVALID_ARGUMENT", "REQUEST_REJECTED"}
UNCERTAIN_CODES = {"CHANGE_FAILED", "BACKEND_ERROR", "TIMEOUT", "UNKNOWN_ERROR"}


def _layers(response: Any) -> list[Mapping[str, Any]]:
    """Lee envoltorios MCP, sin buscar instrucciones en textos de catálogo."""
    layers: list[Mapping[str, Any]] = []
    current = response
    for _ in range(8):
        if not isinstance(current, Mapping):
            break
        layers.append(current)
        nested = current.get("structuredContent")
        if isinstance(nested, Mapping):
            current = nested
            continue
        # Algunos adaptadores solo devuelven un bloque de texto JSON.
        content = current.get("content")
        if isinstance(content, list) and len(content) == 1:
            block = content[0]
            if isinstance(block, Mapping) and block.get("type") == "text":
                try:
                    current = json.loads(block.get("text", ""))
                except (TypeError, ValueError):
                    break
                continue
        break
    else:
        raise ValueError("El anidamiento de la respuesta no se pudo resolver")
    return layers


def _auth_request(layers: Sequence[Mapping[str, Any]]) -> AuthRequest | None:
    for layer in layers:
        connector = layer.get("connector_id")
        link = layer.get("link_id")
        scopes = layer.get("requested_scopes")
        if not isinstance(connector, str) or not connector:
            continue
        if not isinstance(link, str) or not link:
            continue
        if scopes is not None and (
            not isinstance(scopes, list) or not all(isinstance(s, str) for s in scopes)
        ):
            continue
        return AuthRequest(
            connector, link, tuple(scopes) if scopes is not None else None,
            "requested_scopes" in layer,
        )
    return None


def analyze_write(response: Any) -> Decision:
    """Un error exterior siempre prevalece sobre un éxito interior."""
    try:
        layers = _layers(response)
    except ValueError:
        return Decision(Outcome.UNCERTAIN)
    codes: set[str] = set()
    failed = False
    success_signal = False
    trigger_auth = False
    error_layers: list[Mapping[str, Any]] = []
    for layer in layers:
        for flag in ("isError", "is_error"):
            failed |= layer.get(flag) is True
            success_signal |= layer.get(flag) is False
        error = layer.get("error")
        if error is not None:
            failed = True
        if isinstance(error, Mapping):
            error_layers.append(error)
        for source in (layer, error if isinstance(error, Mapping) else {}):
            code = source.get("error_code")
            if isinstance(code, str):
                codes.add(code)
            details = source.get("error_data")
            if isinstance(details, Mapping):
                trigger_auth |= details.get("action") == "TRIGGER_REAUTHENTICATION"
    # Los códigos de gateway pueden llegar sin isError/is_error.
    if codes & AUTH_CODES or trigger_auth:
        auth_code = next(iter(sorted(codes & AUTH_CODES)), None)
        return Decision(Outcome.AUTH_REQUIRED, auth_code,
                        _auth_request([*layers, *error_layers]))
    if "RATE_LIMITED" in codes:
        return Decision(Outcome.RATE_LIMITED, "RATE_LIMITED")
    # Ante señales contradictorias o errores desconocidos no se presume éxito.
    if codes & UNCERTAIN_CODES or len(codes) > 1:
        return Decision(Outcome.UNCERTAIN)
    if codes & REJECTED_CODES:
        return Decision(Outcome.REJECTED, next(iter(codes)))
    if failed or codes or not success_signal:
        return Decision(Outcome.UNCERTAIN)
    return Decision(Outcome.CONFIRMED)


class WriteGate:
    """Una instancia por ejecución, compartida por todos sus destinos.

    Recibe operaciones ya validadas por el agente. Tras una reconexión hay que
    comenzar una ejecución nueva, volver a leer las listas completas y usar
    el registro diario persistente. Una solicitud de auth no levanta el bloqueo.
    """

    def __init__(self) -> None:
        self._global_block = False
        self._uncertain_targets: set[str] = set()

    def execute(
        self,
        target: str,
        append_once: Callable[[], Any],
        request_auth: Callable[..., Any] | None = None,
    ) -> Decision:
        if self._global_block:
            return Decision(Outcome.BLOCKED)
        if target in self._uncertain_targets:
            return Decision(Outcome.UNCERTAIN)
        try:
            decision = analyze_write(append_once())
        except Exception:
            # Un fallo de transporte no permite saber si la escritura se aplicó.
            decision = Decision(Outcome.UNCERTAIN)
        if decision.outcome == Outcome.AUTH_REQUIRED:
            self._global_block = True
            if request_auth is not None and decision.auth_request is not None:
                # Bloquear ANTES de invocar auth, aunque esa petición falle.
                try:
                    request_auth(**decision.auth_request.tool_arguments())
                except Exception:
                    pass  # El resultado sigue siendo AUTH_REQUIRED, nunca CONFIRMED.
        elif decision.outcome == Outcome.RATE_LIMITED:
            self._global_block = True  # El proveedor determina cuándo reanudar.
        elif decision.outcome == Outcome.UNCERTAIN:
            self._uncertain_targets.add(target)
        return decision


@dataclass(frozen=True)
class Readback:
    status: str
    missing: tuple[str, ...] = field(repr=False)


def reconcile_append(
    before: Sequence[str], planned: Sequence[str], after: Sequence[str]
) -> Readback:
    """Compara lecturas completas; conserva orden y cada duplicado previo.

    Informativo: ni siquiera un resultado 'unchanged' autoriza un reintento
    automático de una escritura incierta. El proveedor puede aplicarla tarde.
    """
    before, planned, after = tuple(before), tuple(planned), tuple(after)
    if len(set(planned)) != len(planned) or set(planned).intersection(before):
        raise ValueError("La propuesta contiene duplicados o pistas ya presentes")
    if after[:len(before)] != before:
        return Readback("conflict", planned)
    suffix = after[len(before):]
    if suffix == planned:
        return Readback("confirmed", ())
    if not suffix:
        return Readback("unchanged", planned)
    if suffix == planned[:len(suffix)]:
        return Readback("partial", planned[len(suffix):])
    return Readback("conflict", planned)
