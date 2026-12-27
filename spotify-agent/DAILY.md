# Entrega diaria de canciones

**Problema:** mantener varias listas propias con música nueva sin buscarla a mano.
**Usuario:** la persona dueña de la cuenta de Spotify, en su Mac.

Una vez al día busca canciones del estilo de cada lista, elige hasta cinco y las añade al final. No usa ningún LLM ni servicio de pago adicional. Requiere una app de Spotify Developer con Premium; se crea como indica el [README del kit](lab/starter/spotify-agent/README.md).

## Puesta en marcha

Desde `spotify-agent/`, después de `collect.py --setup`:

```bash
python3 -m spotify_agent --configurar   # Elegir listas, estilos y hora
python3 -m spotify_agent --simular      # Ver la propuesta de hoy, sin añadir nada
python3 -m spotify_agent --instalar     # Activar la entrega diaria
```

Si al instalar ya ha pasado la hora elegida, la entrega de hoy se añade en ese momento.

| Comando | Para qué |
| --- | --- |
| `--estado` | Ver si está activa y la última entrega, con enlaces |
| `--ejecutar` | Añadir ahora la entrega de hoy |
| `--desinstalar` | Parar la entrega diaria |

El Mac debe estar encendido y con la sesión iniciada. Si está en reposo a esa hora, la tarea se ejecuta al despertar. Hay cuatro intentos, uno por hora, por si falla la red. La autorización de Spotify dura 180 días; al caducar, un aviso pide repetir `--configurar`.

La instalación copia el programa a `~/.spotify-agent/app`. Para aplicar una versión nueva hay que repetir `--instalar`.

## Escritura sin aprobación en cada entrega

La regla general del repositorio pide aprobación humana antes de cada acción con impacto. Iratxe aprobó esta excepción el 27/12/2026: elegir las listas e instalar la tarea vale como permiso permanente hasta desinstalarla. El permiso se limita a **añadir al final de las listas elegidas**. El código no contiene ninguna función para borrar, reordenar, crear listas o cambiar su visibilidad.

## Reglas

| Regla | Ejemplo | Prueba |
| --- | --- | --- |
| Hasta 5 listas, 5 canciones por lista y 25 al día | 9 válidas → 5 añadidas; 1 válida → 1 | `test_limit_is_a_maximum` |
| Una entrega por lista y día | Segunda ejecución → 0 añadidas | `test_second_run_same_day_adds_nothing` |
| No repite canciones de ninguna de las listas elegidas, ni otras versiones | «Canción - Remastered» con «Canción» presente → fuera | `test_blocked_and_equivalent_versions_are_excluded` |
| Lo que quitas no vuelve | Añadida ayer y borrada → no se propone | `test_next_day_adds_new_songs_and_respects_removed_ones` |
| Una canción por artista, lista y día | Dos de Ana → una | `test_one_song_per_artist_and_day` |
| Máximo 2 por lista de artistas que ya escuchas o están en ella | 3 conocidos → 2 | `test_at_most_two_familiar_artists_and_liked_first` |
| Duración de 1 a 10 minutos, ambos incluidos | 10:00 → entra; desconocida → fuera | `test_duration_edges_and_unknown` |
| Con el filtro activo, solo letras marcadas como no explícitas | Desconocida → fuera | `test_unknown_explicit_is_excluded_only_when_filtering` |
| Solo listas propias y leídas por completo | Lista ajena o incompleta → se salta | `test_list_that_is_not_yours_is_never_written` |
| Desde 5 horas, pregunta una vez si quieres revisar la lista | 5:00:00 → avisa; un milisegundo menos → no | `test_five_hour_notice_edges_and_asks_once` |
| Una escritura dudosa no se repite ese día | Sin respuesta → lee la lista, no reescribe | `test_uncertain_write_is_not_repeated_and_other_lists_continue` |

## Cómo está hecho

| Módulo | Responsabilidad |
| --- | --- |
| [selection.py](spotify_agent/selection.py) | Reglas y límites, sin red |
| [client.py](spotify_agent/client.py) | Lecturas y la única escritura |
| [recovery.py](spotify_agent/recovery.py) | Clasificación de fallos y bloqueo de escrituras |
| [runner.py](spotify_agent/runner.py) | Orden de la entrega y comprobación posterior |
| [store.py](spotify_agent/store.py) | Configuración, sesión y registro |
| [macos.py](spotify_agent/macos.py) | Tarea diaria y avisos |

Cada escritura se anota antes de enviarse y se comprueba leyendo la lista después.

## Datos privados

Todo se guarda en `~/.spotify-agent`, fuera del repositorio y accesible solo para tu usuario: listas elegidas, sesión, canciones añadidas y última entrega. `session.json` contiene la clave de renovación **sin cifrar**; quien use tu usuario del Mac podría leerla. `runs.jsonl` guarda solo recuentos y errores. Para retirar el acceso, desinstala la tarea, quita la app en la página de aplicaciones de tu cuenta de Spotify y borra la carpeta.

## Límites conocidos

- El encaje depende del filtro de género de Spotify, que ya no publica los géneros de cada artista. No se ha medido si las canciones gustan.
- No interpreta texto libre, estados de ánimo ni idioma.
- No detecta si otra herramienta añade canciones a las mismas listas. Hay que pausarla antes.
- Una escritura que Spotify aplique muy tarde puede sumarse a la entrega de otro día.
- Las pruebas usan un Spotify simulado. La instalación en Mac no se prueba en CI.
