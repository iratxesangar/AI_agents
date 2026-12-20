# Procedencia del material incorporado

Se recuperó el código del laboratorio privado existente, revisión de origen
`e4c58ab3b769f2642422c96b3c2620f3480d8a87`. La importación es una instantánea;
no incorpora el historial Git ni los datos persistidos del Site.

| Material anterior | Conservado en esta PR | Validación reproducible |
| --- | --- | --- |
| Laboratorio guiado y seis fases | `lab/app/spotify-studio.tsx`, `spotify-guide.ts`, `spotify-types.ts` | `npm run check` |
| Motor determinista y perfil observado | `lab/app/spotify-engine.ts` | Diez casos de referencia, filtros conservadores y comparación de capturas |
| Kit Python y recolector de solo lectura | `lab/starter/spotify-agent/` | Siete pruebas originales sin red ni credenciales |
| Guardado y comparación de iteraciones | `lab/app/model.ts`, `persistence.ts`, `api/lab/route.ts`, `db/`, `drizzle/` | Pruebas originales de modelo, API y segunda iteración |
| Recomendaciones por estilo con herramientas nativas | `prompts/daily-recommendations.md` | Plantilla derivada del prompt guardado en la tarea; destinos y estado sustituidos por marcadores |
| Generación privada inicial | `prompts/initial-playlists.md` | Procedimiento explícito; no se ejecuta al importar ni se usa para reemplazar destinos |
| Reconexión y resultados inciertos | `spotify_agent/recovery.py`, `tests/test_recovery.py` | 28 pruebas de la primera versión de esta PR |

## Adaptaciones realizadas

- Se conserva el código funcional del laboratorio y sus pruebas, incluyendo el
  arreglo de guardado de iteraciones. Se retiran el nombre personal y las iniciales
  de la interfaz y del título.
- La configuración de hosting importada contiene únicamente bindings locales
  `DB` y R2 desactivado; no contiene un `project_id` ni concede acceso a un Site.
- No se importan `.git`, credenciales, base de datos, capturas, estado de ejecución
  ni el ZIP generado. El script de empaquetado puede reconstruir el kit desde su fuente.
- Se añaden comandos agregados de comprobación y preparación de su directorio
  temporal. La instalación conserva el lockfile original.
- La plantilla operativa conserva el procedimiento y las restricciones del prompt
  existente. Se parametrizan los cinco destinos, las listas excluidas, la entrada
  libre, los avisos pendientes y las incorporaciones ya confirmadas del día.
- El encargo educativo original permanece separado de la plantilla operativa:
  sus permisos de solo lectura no se amplían al cargarlo en el laboratorio.

## Límites de la evidencia

Las menciones a QA de navegador y consultas reales del README de origen describen
la versión histórica. Las comprobaciones de esta PR se registran en GitHub Actions;
no se atribuyen a ellas nuevas pruebas con una cuenta de Spotify ni un despliegue.
La tarea actual y el Site original no se modifican por esta importación.
