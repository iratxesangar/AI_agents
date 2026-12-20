# Encargo para crear la selección inicial

Plantilla para una petición explícita de creación. **No ejecutar si la persona ya
ha confirmado los destinos de sus recomendaciones.** Una reconexión o un fallo de
escritura no permiten crear listas de reemplazo.

Consulta las señales musicales disponibles con Spotify, distinguiendo artistas,
géneros observados y afinidad inferida. Pregunta por un enfoque solo si falta una
decisión que afecte materialmente al resultado. Permite indicar estilos por texto
libre y combinar esa entrada con cinco estilos sugeridos con razones verificables.

Cuando la persona confirme la creación:

1. Utiliza los estilos, nombres y volumen que haya elegido. Crea una playlist
   privada independiente por estilo con `generate_playlist` si ha pedido una
   selección generada por Spotify. No inventes nombres de canciones ni URIs.
2. Comprueba el resultado de cada herramienta. Si requiere Premium, conexión,
   reconexión o aprobación, respeta ese requisito. Si falla la generación, informa
   y acuerda la alternativa de búsqueda más `create_playlist` y `add_playlist_items`
   antes de utilizarla; no crees silenciosamente otro destino.
3. Usa únicamente el URI y enlace devueltos. Lee las pistas con paginación cuando
   estén `READY`; si aún se están generando, limita las esperas y explica el estado.
4. Crear una lista no acredita que se haya guardado en «Listas/Tuyas». Solo cuando
   la persona pida guardarla, usa `save_to_library` con el URI confirmado. Esto es
   una acción de alta inicial; no forma parte de las entregas recurrentes.
5. Entrega los enlaces y distingue listas creadas, generación pendiente y guardado
   confirmado. Registra los destinos en configuración privada para siguientes
   entregas. No cambies su visibilidad ni publiques sus identificadores en Git.

Tras esa configuración, utiliza `daily-recommendations.md` para acumular novedades
en los destinos ya elegidos. Las reglas de conservación y umbral se aplican por
lista; no se sustituyen canciones para ajustar la selección inicial.
