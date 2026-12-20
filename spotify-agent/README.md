# Agente de recomendaciones de Spotify

Base de ingeniería para mantener recomendaciones musicales con destinos privados,
acumulación de canciones y recuperación segura de errores del conector de ChatGPT.

## Qué está implementado

`spotify_agent/recovery.py` clasifica respuestas de escritura MCP y sus errores
de gateway, incluidas respuestas anidadas y errores sin `is_error`. `WriteGate`
comparte el bloqueo entre los destinos de una ejecución:

- El primer error de autenticación detiene las siguientes escrituras y solicita
  reconexión una sola vez cuando el proveedor incluye los argumentos necesarios.
- Transmite `connector_id`, `link_id` como `target_link_id` y `requested_scopes`
  exactamente como llegan del error. Nunca completa valores desconocidos.
- Una solicitud de reconexión, incluso aceptada por la interfaz, no confirma que
  se recuperaron los permisos ni vuelve a habilitar las escrituras.
- Un timeout, error de backend o resultado desconocido impide repetir la escritura
  en ese destino durante la misma ejecución. Los destinos independientes pueden
  continuar. Un rate limit detiene el lote y requiere respetar la espera del proveedor.
- `reconcile_append` compara dos lecturas completas conservando el orden y cada
  aparición de las pistas anteriores. Informa de incorporaciones completas,
  parciales, ausencia de cambios o conflicto; nunca escribe ni reintenta.

Es un componente local probado con dobles de herramientas, **no un agente autónomo
desplegado**. No incluye acceso HTTP a Spotify, OAuth propio, selección musical,
persistencia del registro diario ni un adaptador conectado a Sites. La ejecución
actual en ChatGPT y sus tareas no importan este código automáticamente. Guardar o
integrar estos archivos no reconecta Spotify ni modifica una tarea programada.

## Ejecutar las pruebas

Desde la raíz del repositorio, con Python 3.11 o 3.12 y sin instalar dependencias:

```bash
cd spotify-agent
python -m unittest discover -s tests -v
```

Las pruebas usan respuestas sintéticas. Cubren el bloqueo de los cinco destinos
tras el primer error de permisos, la solicitud única de reconexión, una escritura
aplicada cuya respuesta se pierde, lecturas con duplicados previos, rate limits,
rechazos parciales y formatos de error MCP/gateway.

## Integrar el componente

El llamador debe completar las comprobaciones de [AGENT_POLICY.md](AGENT_POLICY.md)
antes de invocar `WriteGate.execute`. Debe usar una instancia compartida por
ejecución y conservar de forma privada los resultados de cada destino. La
operación inyectada hace una única llamada a `add_playlist_items`, sin `position`.
El callback de reconexión invoca la herramienta nativa `request_connector_auth`;
sus identificadores solo se usan en memoria y no se registran en logs.

Después de completar la autorización en ChatGPT:

1. Iniciar una ejecución nueva, con el registro diario ya confirmado.
2. Leer de nuevo todos los destinos con paginación y comprobar sus permisos.
3. Reconciliar cualquier escritura incierta antes de preparar novedades. Si el
   proveedor todavía puede aplicar una operación pendiente, detener ese destino.
4. Excluir pistas ya presentes y añadidos confirmados de ese día. Añadir solo lo
   pendiente dentro del volumen autorizado, sin repetir automáticamente el lote.
5. Leer y verificar las incorporaciones antes de presentar el resultado final.

`CONFIRMED` significa que la respuesta de escritura fue positiva; el resumen de
la entrega debe incluir también la verificación posterior de contenido. Las
listas de URIs de `reconcile_append` deben proceder de lecturas completas. El
componente no puede demostrar por sí solo que un llamador paginó correctamente.

No se infiere la privacidad de una lista a partir del nombre de un scope OAuth:
un permiso solicitado por el proveedor no autoriza a cambiar su visibilidad.

## Siguientes pasos para conectar un ejecutor real

1. Adaptador de herramientas nativas: lectura completa, duraciones verificadas,
   permisos y contrato de errores; probarlo con fallos simulados antes de escribir.
2. Registro privado persistente por fecha local, ejecución y destino: candidatos,
   incorporaciones confirmadas, resultados inciertos y avisos pendientes de revisión.
3. Selección musical con evidencia, diversidad y evaluación del encaje; salida
   separada para recomendaciones y canciones realmente incorporadas.
4. Prueba integral autorizada sobre los destinos existentes después de reconectar.

## Privacidad y desarrollo

El repositorio contiene únicamente código y casos sintéticos. Los identificadores
de destinos, historial de escucha, respuestas reales y estado de autenticación
pertenecen a configuración o almacenamiento privado fuera de Git. No guardar
tokens, secretos ni `playback.play_uri` (no se puede cachear). `.gitignore` reduce
errores locales, pero no protege datos que ya estuvieran versionados.

Las mejoras se proponen mediante PR a `development`. La promoción a `production`
y cualquier despliegue o cambio de visibilidad requieren una decisión separada.
