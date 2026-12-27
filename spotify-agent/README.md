# Agente de recomendaciones de Spotify

Este proyecto reúne el laboratorio y el kit de recomendación creados anteriormente,
las instrucciones de generación de playlists y el componente de recuperación de
errores del conector de ChatGPT. Solo contiene código y ejemplos sintéticos.

| Parte | Ubicación | Capacidad |
| --- | --- | --- |
| Laboratorio web original | [lab/](lab/) | Seis fases guiadas, criterios, perfil musical, importación de muestras, feedback, ranking explicable, comparación de capturas y versiones de prácticas |
| Recomendador TypeScript | [lab/app/spotify-engine.ts](lab/app/spotify-engine.ts) | Filtros, afinidad, descubrimiento, diversidad, déficit explícito y diez casos de referencia |
| Kit Python original | [lab/starter/spotify-agent/](lab/starter/spotify-agent/) | Recolector OAuth de solo lectura y recomendador determinista con pruebas sin cuenta |
| Encargo educativo original | [lab/app/spotify-guide.ts](lab/app/spotify-guide.ts) | Contrato y pruebas de cada fase; copia un encargo de lectura para el chat conectado |
| Entrega diaria en Mac | [DAILY.md](DAILY.md) | Añade cada día hasta 5 canciones a cada lista elegida, con registro y comprobación |
| Generación inicial | [prompts/initial-playlists.md](prompts/initial-playlists.md) | Procedimiento para crear listas privadas únicamente cuando la persona lo solicite |
| Recomendaciones por entrega | [prompts/daily-recommendations.md](prompts/daily-recommendations.md) | Plantilla de las instrucciones existentes para cinco destinos, hasta 5 canciones por lista y 25 en total |
| Recuperación | [spotify_agent/recovery.py](spotify_agent/recovery.py) | Clasificación de errores MCP/gateway, reconexión y bloqueo de escrituras inciertas |
| Reglas del ejecutor | [AGENT_POLICY.md](AGENT_POLICY.md) | Evidencia, conservación, paginación, duraciones y avisos independientes de cinco horas |

La procedencia y las adaptaciones de la importación están en [IMPORT.md](IMPORT.md).

## Comprobar el proyecto

Desde la raíz del repositorio:

```bash
cd spotify-agent
python -m unittest discover -s tests -v
python -m unittest discover -s lab/starter/spotify-agent -v
cd lab
npm run install:ci
npm run check
npm run typecheck
python scripts/package-spotify-kit.py
```

Las pruebas Python solo necesitan Python 3.11 o 3.12. El laboratorio requiere
Node 22.13 o superior y las dependencias fijadas en su lockfile. Sus comprobaciones
incluyen los diez casos del recomendador, el contrato de importación, aislamiento
por usuario, persistencia, conflictos, iteraciones inmutables y la regresión del
guardado de la segunda iteración. El ZIP del kit se genera localmente; no se guarda
como binario en Git.

## Dos flujos distintos

El laboratorio educativo importa muestras y propone canciones sin modificar
Spotify. Su encargo original limita las llamadas y prohíbe crear listas como parte
de la práctica. Sus criterios son editables y sirven para experimentar; no
reemplazan automáticamente la configuración de una tarea confirmada.

La plantilla de recomendaciones de `prompts/` corresponde al flujo operativo:
consulta gustos, utiliza los cinco destinos confirmados, evita duplicados, añade
hasta cinco canciones por destino, conserva lo anterior y verifica las escrituras.
El texto libre se combina con los estilos seleccionados. Las preguntas de enfoque
no son un cuestionario fijo. Antes de usarla se deben resolver TODOS sus marcadores
con configuración y estado privados; los marcadores nunca son URIs de Spotify.

No se ejecuta la creación inicial cuando ya hay destinos confirmados. Un fallo de
permisos tampoco autoriza crear reemplazos ni cambiar visibilidad. El horario se
gestiona en la tarea de ChatGPT; versionar estos archivos no lo modifica.

## Recuperación de permisos y escrituras inciertas

`WriteGate` recibe operaciones previamente validadas por el ejecutor. Usar una
instancia compartida por todos los destinos de cada ejecución:

- El primer error de autenticación detiene las siguientes escrituras y solicita
  reconexión una sola vez cuando el proveedor incluye los argumentos necesarios.
- Transmite `connector_id`, `link_id` como `target_link_id` y `requested_scopes`
  exactamente como llegan del error. Nunca completa valores desconocidos.
- Una solicitud en estado `requested` no confirma permisos recuperados ni vuelve
  a habilitar las escrituras.
- Un timeout o resultado incierto bloquea nuevos intentos en ese destino durante
  la ejecución. Los destinos independientes pueden continuar. Un rate limit
  detiene el lote y requiere respetar la espera indicada por el proveedor.
- `reconcile_append` compara dos lecturas completas conservando orden y cada
  duplicado previo. Informa de incorporaciones completas, parciales, ausencia de
  cambios o conflicto. Nunca escribe ni autoriza reintentos por sí mismo.

Después de completar la autorización hay que iniciar una ejecución nueva, leer
todas las listas, reconciliar operaciones inciertas y consultar el registro diario
antes de preparar novedades. Si el proveedor aún puede aplicar una operación
pendiente, detener ese destino. `CONFIRMED` acredita una respuesta positiva de
escritura; el resumen final necesita además la verificación posterior de contenido.

## Estado real de la integración

El laboratorio y el kit son código recuperado y ejecutable para desarrollo. El
ranking determinista no interpreta el contexto libre mediante un LLM: devuelve
`contextApplied: false`. El acceso del kit se prueba en CI con un Spotify simulado.
El 27/12/2026 `collect.py --setup` y `--check` funcionaron en un Mac con una cuenta real:
las tres lecturas respondieron. La renovación de la sesión y las capturas siguen sin
probarse con una cuenta real.

La [entrega diaria](DAILY.md) es un proceso autónomo para Mac: usa la API de Spotify,
`WriteGate` y un registro diario propio. Está probada con un Spotify simulado y falta
validarla con una cuenta real. La plantilla de `prompts/` es un flujo aparte para las
herramientas nativas de ChatGPT. No deben escribir los dos en las mismas listas.

Esta PR no despliega un Site, no reconecta Spotify, no ejecuta recomendaciones
reales ni modifica tareas. La copia del laboratorio no incluye la identidad del
Site original ni su base de datos. [lab/README.md](lab/README.md) explica el entorno
local y la configuración sin acceso a la instancia original.

## Privacidad y desarrollo

Mantener destinos, historial, capturas reales, avisos y registro diario fuera de
Git, en almacenamiento privado. No guardar tokens, secretos ni `playback.play_uri`.
No deducir privacidad de una lista por el nombre de un scope OAuth. `.gitignore`
reduce errores locales, pero no protege datos ya versionados.

Las mejoras se proponen mediante PR a `development`. La promoción a `production`
y cualquier despliegue o cambio de visibilidad se realizan por separado.
