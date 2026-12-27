"""Contratos estrictos del corpus y de las salidas del planificador.

Pydantic solo se usa en la evaluación. La aplicación sigue funcionando con la
biblioteca estándar de Python.
"""
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Estricto(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


# --- Salidas del planificador ---

class Fuente(Estricto):
    url: str
    title: str
    excerpt: str
    published: str
    platform: Literal["", "Instagram", "TikTok"]
    consulted: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")

    @field_validator("url")
    @classmethod
    def solo_web(cls, value):
        parts = urlsplit(value)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError("solo se admiten URLs http o https")
        return value


class FuenteDeRuta(Fuente):
    numero: int = Field(ge=1)
    titulo: str
    extracto: str


class Investigacion(Estricto):
    text: str = Field(min_length=1)
    sources: list[Fuente]


class Ruta(Estricto):
    title: str = Field(min_length=1)
    text: str = Field(min_length=1, max_length=14000)
    summary: str
    days: int = Field(ge=1)
    nights: int = Field(ge=0)
    review_again: list[Literal["ritmo", "descanso", "imprescindibles", "presupuesto"]] | None = None


class Propuesta(Estricto):
    text: str = Field(min_length=1)
    routes: list[Ruta] = Field(min_length=1, max_length=3)
    recommended: int = Field(ge=1)
    sources: list[FuenteDeRuta]

    @model_validator(mode="after")
    def recomendada_existe(self):
        if self.recommended > len(self.routes):
            raise ValueError("la ruta recomendada no existe")
        return self


# --- Corpus ---

class Turno(Estricto):
    """Una respuesta simulada de proveedor. Exactamente una forma por turno."""
    resultados: list[str | dict[str, str]] | None = None  # Tavily: ids del catálogo o fuentes completas
    respuesta: dict[str, Any] | None = None  # Gemini: JSON válido
    texto: str | None = None  # Gemini: texto tal cual, por ejemplo JSON roto
    http: int | None = None
    cuerpo: dict[str, Any] = {}
    timeout: bool = False
    veces: int = Field(default=1, ge=1)

    @model_validator(mode="after")
    def una_forma(self):
        forms = [self.resultados is not None, self.respuesta is not None, self.texto is not None,
                 self.http is not None, self.timeout]
        if sum(forms) != 1:
            raise ValueError("cada turno necesita exactamente una forma de respuesta")
        return self


class Llamadas(Estricto):
    tavily: int
    gemini: int


class Espera(Estricto):
    estado: Literal["resultado", "abstencion", "rechazado"]
    opciones: list[str] | None = None  # nombres exactos: detecta tanto lo que sobra como lo que falta
    aparece: list[str] = []
    no_aparece: list[str] = []
    fuentes: int | None = None
    rutas: int | None = None
    dias: int | None = None
    noches: int | None = None
    recomendada: int | None = None
    revisar: list[str] | None = None
    llamadas: Llamadas | None = None
    peticion_incluye: list[str] = []


class Paso(Estricto):
    accion: Literal["investigar", "proponer", "ajustar"]
    ficha: dict[str, str]
    buscador: list[Turno] = []
    modelo: list[Turno] = []
    ruta: str = ""
    nota: str = ""
    decisiones: dict[str, str] = {}
    espera: Espera


class Caso(Estricto):
    id: str = Field(pattern=r"^[A-Z]\d{2}$")
    nombre: str
    regla: str
    pasos: list[Paso] = Field(min_length=1)
