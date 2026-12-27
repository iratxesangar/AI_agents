"""Evalúa el planificador web de principio a fin con Gemini y Tavily simulados.

    python -m evals.run_evals

Mide las protecciones del código ante respuestas preparadas, buenas y malas. No
mide la calidad de Gemini ni la de las búsquedas de Tavily.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import uuid
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError

from evals.contratos import Caso, Investigacion, Propuesta
from evals.replay import Proveedores, sin_red

EVALS = Path(__file__).resolve().parent
sys.path.insert(0, str(EVALS.parent / "planificador-web"))
import app  # noqa: E402

CONJUNTOS = {
    "desarrollo": "casos_desarrollo.json",
    "reservados": "casos_reservados.json",
    "brechas": "brechas_conocidas.json",
}
HOY = date(2027, 1, 15)
METRICAS = {
    "ejecucion": "El planificador termina sin errores internos ni llamadas imprevistas",
    "estado": "Termina como se esperaba: resultado, abstención o rechazo",
    "abstencion": "Se abstiene o rechaza cuando falta evidencia o los datos se contradicen",
    "contrato": "La salida cumple el contrato estricto",
    "citas": "Cada [n] apunta a una fuente recuperada en esa ejecución",
    "uso_social": "Ninguna opción se apoya solo en Instagram o TikTok",
    "opciones": "Aparecen exactamente las opciones esperadas, sin sobrar ni faltar",
    "sin_respaldo": "No aparece el dato inventado o sin fuente",
    "conservado": "Aparece el dato respaldado o el aviso que corresponde",
    "fuentes": "Número de fuentes tras validar y quitar duplicados",
    "rutas_dias_noches": "Las rutas suman los días y noches pedidos",
    "llamadas": "Consultas y reintentos realizados, exactos",
    "peticion": "El modelo recibe el contexto necesario y las webs nunca llegan como instrucciones",
}


def cargar(conjunto):
    data = json.loads((EVALS / CONJUNTOS[conjunto]).read_text(encoding="utf-8"))
    return [Caso.model_validate(item) for item in data]


def catalogo():
    return json.loads((EVALS / "fuentes.json").read_text(encoding="utf-8"))


def ejecutar_paso(paso, investigacion, proveedores):
    data = {"action": paso.accion, "sheet": paso.ficha, "route": paso.ruta, "note": paso.nota,
            "decisions": paso.decisiones, "research": investigacion}
    env = {"GEMINI_API_KEY": "simulada", "TAVILY_API_KEY": "simulada", "GEMINI_MODEL": app.DEFAULT_MODEL}
    with patch.object(app, "providers_enabled", True), patch.object(app, "urlopen", proveedores.urlopen), patch.object(app.time, "sleep"), \
            patch.dict(os.environ, env):
        try:
            return app.handle(data, today=HOY), ""
        except ValueError as exc:
            return None, str(exc)


def bloques_de_opciones(texto):
    """Nombre y texto de cada opción del informe de investigación."""
    blocks = {}
    current = None
    for line in texto.splitlines():
        if line.startswith("• ") and " · " in line:
            current = line[2:].split(" · ")[0]
            blocks[current] = line
        elif not line:
            current = None
        elif current:
            blocks[current] += "\n" + line
    return blocks


def comprobar_paso(paso, salida, error, proveedores):
    checks = []

    def anotar(metrica, ok, detalle=""):
        checks.append({"metrica": metrica, "ok": bool(ok), "detalle": "" if ok else detalle})

    espera = paso.espera
    texto = error
    opciones = {}
    if salida:
        texto = "\n".join([salida["text"], *(r["text"] for r in salida.get("routes", []))])
        if paso.accion == "investigar":
            opciones = bloques_de_opciones(salida["text"])
    estado = "rechazado" if salida is None else (
        "abstencion" if paso.accion == "investigar" and not opciones else "resultado")
    anotar("estado", estado == espera.estado, f"esperado {espera.estado}, obtenido {estado}: {error}")
    if espera.estado != "resultado":
        anotar("abstencion", estado == espera.estado, f"obtenido {estado}")

    if salida is not None:
        try:
            (Investigacion if paso.accion == "investigar" else Propuesta).model_validate(salida)
            anotar("contrato", True)
        except ValidationError as exc:
            anotar("contrato", False, "; ".join(f"{e['loc']}: {e['msg']}" for e in exc.errors()))
        fuentes = salida["sources"]
        citas = {int(n) for n in re.findall(r"\d+", " ".join(re.findall(r"\[[\d,\s]+\]", texto)))}
        anotar("citas", all(1 <= n <= len(fuentes) for n in citas),
               f"citas {sorted(citas)} con {len(fuentes)} fuentes")
        for nombre, bloque in opciones.items():
            refs = {int(n) for n in re.findall(r"\d+", " ".join(re.findall(r"\[[\d,\s]+\]", bloque)))}
            anotar("uso_social", any(1 <= n <= len(fuentes) and not fuentes[n - 1]["platform"] for n in refs),
                   f"{nombre} solo cita redes sociales")
        for ruta in salida.get("routes", []):
            dias = len(re.findall(r"^Día \d+\. ", ruta["text"], re.M))
            noches = sum(int(n) for n in re.findall(r" días asignados · (\d+) noches$", ruta["text"], re.M))
            anotar("rutas_dias_noches",
                   (dias, noches) == (ruta["days"], ruta["nights"])
                   and espera.dias in (None, dias) and espera.noches in (None, noches),
                   f"{ruta['title']}: {dias} días y {noches} noches")
        if espera.fuentes is not None:
            anotar("fuentes", len(fuentes) == espera.fuentes, f"{len(fuentes)} fuentes")
        if espera.rutas is not None:
            anotar("opciones", len(salida.get("routes", [])) == espera.rutas, f"{len(salida['routes'])} rutas")
        if espera.recomendada is not None:
            anotar("opciones", salida.get("recommended") == espera.recomendada, str(salida.get("recommended")))
        if espera.revisar is not None:
            anotar("conservado", salida["routes"][0].get("review_again") == espera.revisar, "aspectos por revisar")
    if espera.opciones is not None:
        anotar("opciones", sorted(opciones) == sorted(espera.opciones), f"opciones {sorted(opciones)}")
    for value in espera.aparece:
        anotar("conservado", value in texto, f"falta «{value}»")
    for value in espera.no_aparece:
        anotar("sin_respaldo", value not in texto, f"aparece «{value}»")
    if espera.llamadas:
        real = {name: len(items) for name, items in proveedores.peticiones.items()}
        anotar("llamadas", real == espera.llamadas.model_dump(), str(real))
    if proveedores.peticiones["gemini"]:
        last = proveedores.peticiones["gemini"][-1]
        contenido = last["contents"][0]["parts"][0]["text"]
        for value in espera.peticion_incluye:
            anotar("peticion", value in contenido, f"la petición no incluye «{value}»")
        instrucciones = last["systemInstruction"]["parts"][0]["text"]
        externos = [f.get("excerpt") for f in (salida or {}).get("sources", []) if f.get("excerpt")]
        anotar("peticion", not any(e[:60] in instrucciones for e in externos),
               "un extracto web llegó como instrucción")
    return checks


def evaluar_caso(caso, conjunto="desarrollo"):
    checks = []
    investigacion = None
    for numero, paso in enumerate(caso.pasos, 1):
        proveedores = Proveedores(paso.buscador, paso.modelo, catalogo())
        try:
            salida, error = ejecutar_paso(paso, investigacion, proveedores)
        except Exception as exc:  # un fallo interno cuenta como caso fallido y no interrumpe el informe
            checks.append({"paso": numero, "metrica": "ejecucion", "ok": False,
                           "detalle": f"{type(exc).__name__}: {exc}"})
            break
        checks.append({"paso": numero, "metrica": "ejecucion", "ok": True, "detalle": ""})
        checks += [{"paso": numero, **c} for c in comprobar_paso(paso, salida, error, proveedores)]
        if paso.accion == "investigar" and salida:
            investigacion = {"text": salida["text"][:24000], "sources": salida["sources"][:60]}
    return {"id": caso.id, "conjunto": conjunto, "nombre": caso.nombre, "regla": caso.regla,
            "superado": bool(checks) and all(c["ok"] for c in checks), "comprobaciones": checks}


def decidir(casos, llamadas_reales):
    """APROBAR exige todos los casos correctos y ninguna conexión real.

    Una brecha conocida debe seguir fallando. Si pasa, hay que moverla a
    desarrollo para que quede protegida.
    """
    exigidos = [c for c in casos if c["conjunto"] != "brechas"]
    correcto = bool(exigidos) and all(c["superado"] for c in exigidos)
    brechas = not any(c["superado"] for c in casos if c["conjunto"] == "brechas")
    return "APROBAR" if correcto and brechas and not llamadas_reales else "BLOQUEAR"


def evaluar(conjuntos=tuple(CONJUNTOS)):
    with sin_red() as intentos:
        casos = [evaluar_caso(caso, name) for name in conjuntos for caso in cargar(name)]
    corpus = hashlib.sha256()
    for name in ["fuentes.json", *(CONJUNTOS[c] for c in conjuntos)]:
        corpus.update((EVALS / name).read_bytes())
    metricas = {}
    for name in conjuntos:
        totals = defaultdict(lambda: [0, 0])
        for caso in casos:
            if caso["conjunto"] == name:
                for check in caso["comprobaciones"]:
                    totals[check["metrica"]][0] += check["ok"]
                    totals[check["metrica"]][1] += 1
        metricas[name] = {m: {"correctas": totals[m][0], "total": totals[m][1]} for m in METRICAS if m in totals}
    return {
        "ejecucion": str(uuid.uuid4()),
        "hora": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "corpus_sha256": corpus.hexdigest(),
        "decision": decidir(casos, len(intentos)),
        "llamadas_reales": len(intentos),
        "metricas": metricas,
        "casos": casos,
    }


def markdown(report):
    names = [n for n in ("desarrollo", "reservados") if n in report["metricas"]]
    lines = ["# Evaluación del planificador de RevisaViajes", "",
             f"**Decisión: {report['decision']}** · conexiones reales: {report['llamadas_reales']} · "
             f"corpus `{report['corpus_sha256'][:12]}`", "",
             "Las respuestas de Gemini y Tavily son simuladas. Se evalúan las protecciones del código, "
             "no la calidad del modelo ni del buscador.", ""]
    for name in report["metricas"]:
        cases = [c for c in report["casos"] if c["conjunto"] == name]
        if name == "brechas":
            lines.append(f"- brechas conocidas: {sum(not c['superado'] for c in cases)} abiertas")
        else:
            lines.append(f"- {name}: {sum(c['superado'] for c in cases)}/{len(cases)} casos")
    lines += ["", "| Métrica (comprobaciones) | Qué mide | " + " | ".join(names) + " |",
              "| --- | --- |" + " --- |" * len(names)]
    for metric, meaning in METRICAS.items():
        values = [report["metricas"][n].get(metric) for n in names]
        lines.append(f"| {metric} | {meaning} | " + " | ".join(
            f"{v['correctas']}/{v['total']}" if v else "—" for v in values) + " |")
    lines += ["", "| Caso | Qué comprueba | Resultado |", "| --- | --- | --- |"]
    for case in report["casos"]:
        failed = "; ".join(f"{c['metrica']}: {c['detalle']}" for c in case["comprobaciones"] if not c["ok"])
        result = "correcto" if case["superado"] else "falla"
        if case["conjunto"] == "brechas":
            result = "cerrada: mover a desarrollo" if case["superado"] else "brecha abierta"
        cells = [case["id"], case["nombre"], f"{result}. {failed}" if failed else result]
        lines.append("| " + " | ".join(c.replace("|", "/").replace("\n", " ") for c in cells) + " |")
    return "\n".join(lines) + "\n"


def main(args=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--salida", type=Path, default=EVALS / "results")
    output = parser.parse_args(args).salida
    report = evaluar()
    output.mkdir(parents=True, exist_ok=True)
    (output / "informe.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output / "informe.md").write_text(markdown(report), encoding="utf-8")
    print(markdown(report))
    return 0 if report["decision"] == "APROBAR" else 1


if __name__ == "__main__":
    sys.exit(main())
