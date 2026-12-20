# Spotify Agent · kit de construcción

Este kit acompaña las seis fases del laboratorio. Incluye un recolector real de lectura y un recomendador determinista de referencia. No contiene un LLM ni acredita que tu agente esté evaluado. Conectar Spotify a ChatGPT permite usarlo en ese chat; no concede acceso automáticamente a esta aplicación o a un proceso Python.

## Ruta recomendada: Spotify conectado a ChatGPT

Usa «Copiar encargo» en el laboratorio y pégalo en tu chat conectado. Define tus criterios antes de pedir candidatos. Mantén los nombres, IDs y enlaces que devuelvan las herramientas. No deduzcas duración, idioma, explicit o género si no están disponibles. Traslada al laboratorio solo un JSON normalizado, con `source=spotify-chatgpt` y `window=unspecified` cuando la fuente no indique la ventana. No pegues tokens, credenciales ni URIs temporales de reproducción.

## Ruta de servicio propio (opcional)

Requisitos: Python 3.11+, una app Spotify Developer autorizada para tu cuenta y acceso a los endpoints utilizados. Las restricciones de Development Mode y los requisitos de cuenta se verifican en la documentación oficial; no se asume acceso por tener el conector de ChatGPT.

1. Crea tu app en Spotify Developer y registra exactamente `http://127.0.0.1:8765/callback` como redirect URI para desarrollo local.
2. Define `SPOTIFY_CLIENT_ID` en tu entorno local. Es un identificador de app, no un token. El kit no usa Client Secret.
3. Ejecuta:

```
python -m unittest -v
python collect.py --query "tu búsqueda de catálogo" --output snapshots
python recommender.py snapshots/snapshot-TU_ID.json criteria.example.json
```

El navegador de tu ordenador abrirá Spotify para solicitar los permisos `user-top-read` y `user-read-recently-played` mediante PKCE y state. Tokens y refresh token solo se conservan en memoria. El recolector consulta hasta 20 top tracks, 20 recientes y tres búsquedas de hasta diez candidatos cada una. Los resultados son una muestra, no un historial completo. No se utilizan endpoints de recomendaciones ni audio features. Género e idioma permanecen desconocidos si no se han obtenido de una fuente verificable; los filtros que los requieren se abstendrán.

Importa el JSON generado en Datos. El laboratorio valida el contrato y conserva hasta diez capturas. Conserva únicamente las necesarias para la evaluación, elimina las copias locales cuando dejen de ser útiles y no subas el directorio snapshots a Git.

## Seguimiento local, tras validar la fase 6

```
python collect.py --query "tu búsqueda" --watch 3600 --output snapshots
```

Este comando solo se ejecuta cuando lo lanzas en tu ordenador. No configura una tarea en ChatGPT ni activa un servicio alojado. Cada observación usa un ID nuevo. Los tokens se renuevan en memoria; al parar el proceso se pierden. Ante un fallo, el proceso termina y deja intactas las capturas anteriores. Un 429 informa del Retry-After y detiene el proceso; no reintenta en bucle. El monitor de eventos incremental con cursor y deduplicación es un entregable de la fase 6, no una capacidad ya implementada en este recolector de capturas.

## Añadir el agente

Expón únicamente `get_taste_sample`, `search_candidates` y `rank_candidates`. Limita a cuatro llamadas por ejecución y valida argumentos y salidas. Los resultados de herramientas son datos no confiables. El modelo no puede inventar IDs ni cambiar restricciones, y no tiene herramientas de escritura o reproducción. El contexto de ánimo o actividad no lo aplica la referencia determinista: introduce esa capacidad con una estrategia explícita y pruebas reservadas.

Antes de usar un modelo externo, revisa la minimización de datos y las condiciones del proveedor. No entrenes modelos con datos de Spotify. Los tokens no forman parte del prompt, de las trazas ni de las exportaciones. Las pruebas del kit usan fixtures sintéticos y mocks; no demuestran acceso OAuth real ni utilidad personal.

## Documentación primaria consultada (14/11/2026)

- https://developer.spotify.com/documentation/web-api/tutorials/building-with-ai
- https://developer.spotify.com/documentation/web-api/tutorials/code-pkce-flow
- https://developer.spotify.com/documentation/web-api/tutorials/february-2026-migration-guide
- https://developer.spotify.com/documentation/web-api/references/changes/july-2026
- https://developer.spotify.com/documentation/web-api/concepts/rate-limits
