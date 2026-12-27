# AI Agents

Portfolio y laboratorio de proyectos de agentes IA y automatización. Cada proyecto mantiene su código, dependencias y documentación en una carpeta independiente.

| Proyecto | Carpeta | Estado |
|---|---|---|
| RevisaViajes | [revisaviajes/](revisaviajes/) | Prototipo documental con motor offline y revisión opcional mediante API; planificador web con [evaluación sin APIs](revisaviajes/evals/README.md) |
| Radar Data & AI | [radar-data-ai/](radar-data-ai/) | Copia del código del Site privado; herramientas MCP e historial persistente |
| Data Quality Triage Agent | [data-quality-triage-agent/](data-quality-triage-agent/) | Triaje seguro e investigador documental local con citas verificables |
| Data Quality Metrics Agent | [data-quality-metrics-agent/](data-quality-metrics-agent/) | Práctica local y determinista que mide nulos y duplicados de un CSV en solo lectura |
| Spotify Agent | [spotify-agent/](spotify-agent/) | Laboratorio guiado, recomendadores TypeScript/Python, plantillas de playlists y recuperación de errores y [entrega diaria en Mac](spotify-agent/DAILY.md) |

La integración no despliega servicios ni mueve bases de datos o tareas programadas. Consulta [MIGRATION.md](MIGRATION.md) para conocer repositorios, ramas y commits de origen. El historial anterior de los proyectos importados se conserva en sus repositorios originales.

## Crear un agente nuevo

Parte de la [plantilla](docs/plantilla-agente/README.md) y sigue la [guía para crear agentes](docs/guia-agentes.md), que recoge los criterios de diseño, evidencia, evaluación y privacidad e incluye la lista de comprobación previa al pull request. Las sesiones de Claude Code leen las reglas obligatorias desde [CLAUDE.md](CLAUDE.md).

## Validación por proyecto

```bash
(cd revisaviajes && python -m pip install -r requirements-dev.txt && python -m unittest discover -s tests && python -m evals.run_evals)
(cd radar-data-ai && npm run build && npm run validate)
(cd data-quality-triage-agent && python -m pip install -r requirements-dev.txt && python -m pytest -q && python -m evals.run_evals && python -m evals.run_investigation_evals && python -m evals.run_retrieval_evals)
(cd data-quality-metrics-agent && python -m quality_agent.evaluate)
(cd spotify-agent && python -m unittest discover -s tests -v)
```

GitHub Actions mantiene las pruebas de RevisaViajes y la evaluación de su planificador, valida el artefacto de
Radar y ejecuta las suites locales de los agentes de calidad de datos (triaje y
métricas) y de Spotify.

## RevisaViajes: instrucciones de uso

## Inicio recomendado: sin API

```bash
cd revisaviajes
python agent.py examples/local_con_errores.json --local --out revision_local
```

Consulta [el modo local](revisaviajes/LOCAL.md). No requiere clave ni conexión. La API ahora solo se activa con --api explícito.


Proyectos de agentes IA y automatización documental.

## RevisaViajes

Prototipo Python que revisa itinerarios y documentación de reservas, devuelve hallazgos con evidencias y exporta HTML/JSON. Consulta [instalación, ejecución y limitaciones](revisaviajes/README.md).

```bash
cd revisaviajes
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests
python agent.py examples/itinerario.txt --extract-only
```

Windows: activa el entorno con `.venv\Scripts\activate`.

La prueba de extracción es local y no requiere una clave. La revisión IA requiere OPENAI_API_KEY y un modelo habilitado en la cuenta API. No hay despliegue activo.

## Configuración local de la clave

Desde la carpeta `revisaviajes`, introduce la clave mediante entrada oculta:

```bash
python -c "import getpass,os,subprocess,sys; env=os.environ.copy(); env['OPENAI_API_KEY']=getpass.getpass('Clave OpenAI: '); subprocess.run([sys.executable,'agent.py','--api','inputs/itinerario.pdf','--model','TU_MODELO','--out','revision_001'],env=env,check=True)"
```

Sustituye TU_MODELO por un modelo disponible compatible con Responses y Structured Outputs. Crea `inputs` y guarda allí tus documentos. El comando transmite texto a la API y puede generar costes. No guarda la clave en disco. No se cargan archivos .env automáticamente.

## Trabajo con Git

Para cada mejora, crea una rama desde `development` y abre un pull request con destino a `development`. La promoción a `production` se realiza por separado; no integrar cambios directamente en `main`. GitHub Actions ejecuta las pruebas locales en Python 3.11 y 3.12, sin claves ni llamadas al modelo.

Los documentos privados se guardan en `inputs/` o `private/`, excluidos de Git. Guarda cualquier informe en `revision_.../`, también excluido. No publiques claves, datos personales o confirmaciones reales. `.gitignore` no elimina archivos que ya estén versionados.

## Estado

Extracción y cinco pruebas locales verificadas. Llamada real al modelo y fiabilidad semántica pendientes de evaluación. Sin licencia de código abierto añadida; elegir licencia antes de ofrecer derechos de reutilización.
