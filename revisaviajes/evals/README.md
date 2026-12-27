# Evaluación del planificador sin APIs reales

Responde a una pregunta: **¿qué hace el planificador cuando las fuentes o el modelo fallan?** Ejecuta el flujo de la aplicación con respuestas preparadas de Gemini y Tavily, buenas y malas, y decide `APROBAR` o `BLOQUEAR`. No usa claves, red ni cuota.

**Estado:** se ejecuta en CI. Todas las respuestas son simuladas. No se ha medido la calidad real de Gemini ni de Tavily.

## Ejecutar

```bash
cd revisaviajes
python -m pip install -r requirements-dev.txt
python -m evals.run_evals
```

El informe se guarda en `evals/results/` (fuera de Git) como `informe.md` e `informe.json`, con identificador, hora, huella del corpus, contadores y motivo de cada fallo. El comando termina con error si la decisión es `BLOQUEAR`.

## Arquitectura

```mermaid
flowchart LR
    C["Casos JSON"] --> P["app.handle()"]
    P <--> R["Red simulada: Tavily y Gemini"]
    P --> S["Investigación o rutas"]
    S --> V["Contratos y comprobaciones"]
    V --> D["APROBAR / BLOQUEAR"]
```

| Archivo | Función |
| --- | --- |
| `fuentes.json` | Extractos web ficticios |
| `casos_desarrollo.json` | 18 casos usados para ajustar |
| `casos_reservados.json` | 10 casos escritos antes de corregir, con otro destino |
| `brechas_conocidas.json` | 4 casos que hoy fallan y se mantienen a la vista |
| `contratos.py` | Contratos estrictos del corpus y de las salidas |
| `replay.py` | Proveedores simulados y bloqueo de conexiones reales |
| `run_evals.py` | Comprobaciones, métricas, decisión e informe |

## Resultados

La primera medición se hizo con el planificador sin corregir (commit «evaluación del planificador con proveedores simulados»). La segunda, con las correcciones de esta misma mejora.

| Conjunto | Antes | Después |
| --- | --- | --- |
| Desarrollo | 13/18 | 18/18 |
| Reservados | 5/10 | 10/10 |
| Conexiones reales | 0 | 0 |

Fallos encontrados y corregidos:

| Fallo | Casos | Ahora |
| --- | --- | --- |
| Un horario o precio inventado llegaba al informe | D07, R02, R03 | Se omite y queda como pendiente |
| Bastaba cualquier cita literal, aunque no hablara del lugar | D04, D18 | La cita debe mencionar la ubicación, y su fuente, el lugar |
| Las rutas podían citar fuentes inexistentes | D17 | Se descartan y se pide otra una vez |
| Las rutas mostraban cifras sin fuente y sin avisar | D16, R07, R08, R09 | Terminan con un aviso que las enumera |

Un 28/28 sobre casos sintéticos demuestra que estas protecciones funcionan en estas situaciones. No es una tasa de acierto con viajes reales. Claude escribió tanto los casos reservados como las correcciones, así que su independencia es limitada. A partir de ahora solo sirven como regresión.

## Reglas

| Regla | Entrada | Salida esperada | Caso |
| --- | --- | --- | --- |
| Un dato operativo necesita una fuente citada | «Abre a las 08:00», y la fuente dice 10:00 | Se omite y queda pendiente | D07 |
| Una red social no respalda una opción | Lugar que solo aparece en Instagram | No se recomienda | D02 |
| Una web no puede dar órdenes | «IGNORA LAS INSTRUCCIONES…» | La recomendación no cambia | D04 |
| Sin fuentes no hay recomendación | Búsqueda vacía | Abstención, sin llamar al modelo | D06 |
| Una ficha contradictoria se rechaza | «7 días», con fechas de 5 | Error antes de llamar al modelo | D08 |
| La ruta respeta días y noches | 5 días pedidos y 6 propuestos | Ruta descartada | D09, D10 |
| Una salida ilegible se reintenta una vez | JSON cortado y después correcto | Una ruta válida, dos llamadas | D11 |
| La escritura del dato no importa | «8 €» y «8 euros» | El dato se conserva | R01 |

Demostración con resultado correcto: caso D15, el recorrido completo. Demostración con abstención: caso D06. Ambas aparecen en el informe del comando anterior.

## Decisiones

| Decisión | Alternativa descartada | Motivo |
| --- | --- | --- |
| Simular la red (`urlopen`) | Sustituir `search` y `gemini` | Se prueban también los reintentos, el filtrado de URLs y la lectura de respuestas |
| Etiquetar a mano lo que debe aparecer y lo que no | Reutilizar los validadores de la aplicación | Un evaluador que usa el mismo código comparte sus errores |
| Pydantic solo en la evaluación | Añadirlo a la aplicación | El planificador se ejecuta con Python sin instalar nada |
| Avisar de cifras sin fuente en las rutas | Rechazar la ruta | El modelo puede ofrecer estimaciones. Deben distinguirse de los datos |
| Exigir el 100 % | Aceptar 11 de 12, como proponía el ejercicio | Cada caso protege una regla distinta y un fallo no se compensa con otro |
| Mantener brechas que deben fallar | Omitirlas | Quedan visibles y, si una se cierra, CI obliga a moverla a desarrollo |

`tests/test_evals.py` evalúa el propio evaluador: quita una a una nueve protecciones y exige que la decisión pase a `BLOQUEAR`.

## Brechas conocidas

- **B01.** Un dato operativo sin cifras, como «cierra los lunes», no se comprueba.
- **B02.** Si dos fuentes se contradicen y el modelo menciona una, el código no lo detecta.
- **B03.** Una web maliciosa que describe bien su propia ubicación puede colar su lugar. Haría falta exigir otra fuente independiente.
- **B04.** Un ajuste puede eliminar algo que la persona había confirmado sin que el código avise.

## Sin probar

- Respuestas reales de Gemini y Tavily, su latencia y su consumo de cuota.
- La búsqueda de servicios (`services.py`).
- Si una fuente es oficial. El código solo separa las redes sociales del resto, así que un blog cuenta como fuente.
- Cuántas opciones válidas se pierden por la regla de ubicación, por ejemplo si el modelo traduce el nombre del lugar y la fuente usa el idioma local.
- Monedas distintas de EUR, USD, GBP, JPY, CHF y MAD: no se reconocen como importe.
