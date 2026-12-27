# Guía para crear agentes

Criterios comunes para los agentes de este repositorio. Las reglas obligatorias están resumidas en [CLAUDE.md](../CLAUDE.md). Aquí se explica cómo aplicarlas y cómo comprobar que se cumplen.

## Orden de trabajo

1. Rellenar la [plantilla de README](plantilla-agente/README.md): problema, usuario, límites y reglas.
2. Convertir cada regla en un caso de prueba con entrada y salida esperada.
3. Definir los contratos de entrada y salida.
4. Programar la versión determinista y sus herramientas de lectura.
5. Añadir trazas, reintentos y casos de abstención.
6. Evaluar. Añadir un LLM solo si aporta algo que se pueda medir frente a la versión determinista.
7. Preparar las dos demos: una con resultado correcto y otra en la que el agente se abstiene.

## Estructura de carpetas

Los nombres se adaptan al lenguaje, pero cada responsabilidad debe poder localizarse:

```text
mi-agente/
├── README.md      problema, reglas, arquitectura, demos, decisiones y límites
├── app/           contratos, reglas, herramientas y orquestación en módulos separados
├── fixtures/      datos ficticios para demos y pruebas
├── tests/         pruebas de reglas, contratos, herramientas y fallos
└── evals/         casos de desarrollo, casos reservados y evaluador
```

Las trazas y los resultados locales se generan fuera de Git, mediante `.gitignore`.

## 1. Diseño

**Reglas con sus bordes.** Una regla con umbral aclara si el valor exacto cuenta: «desde 100» y «más de 100» son reglas distintas. La misma definición se usa en la interfaz, las herramientas, las tareas programadas y los contadores.

**Una sola fuente para cada regla.** Catálogos, umbrales y listas se definen una vez y se importan. Dos copias acaban divergiendo.

**Reparto entre código y LLM**

| En código comprobable | Puede hacerlo un LLM |
| --- | --- |
| Umbrales, exclusiones y severidad | Interpretar una petición en lenguaje natural |
| Permisos y aprobación humana | Extraer datos, con el fragmento que los respalda |
| Validación de contratos, citas y URLs | Asignar un texto a una categoría cerrada |
| Identidad, deduplicación y guardado | Redactar a partir de evidencia ya recuperada |

**Contratos estrictos.** Campos desconocidos, tipos erróneos y combinaciones incoherentes se rechazan. Las reglas críticas van dentro del contrato: por ejemplo, una incidencia P1 sin aprobación humana no es una salida válida. Referencia: [schemas.py](../data-quality-triage-agent/app/schemas.py).

**Permisos mínimos.** Las herramientas leen. Si una escribe, el README justifica por qué, qué toca y quién lo aprueba. Una petición no permitida se rechaza antes de invocar la herramienta.

**Interfaz honesta.** Un botón que solo prepara una consulta dice «Preparar», no «Buscar».

## 2. Evidencia e incertidumbre

- La salida separa hechos, hipótesis, estimaciones y recomendaciones.
- Una cita válida cumple dos condiciones: la fuente se recuperó en esa ejecución y su contenido respalda la afirmación. Comprobar que el identificador existe solo cubre la primera.
- La cita permite localizar el dato: documento, sección o líneas y, si procede, fecha o hash.
- `desconocido` es un valor permitido. Un dato sin fuente queda pendiente y no se completa por deducción.
- La prioridad o el encaje se muestran aparte de la certeza. Algo puede interesar mucho y estar sin confirmar.
- Las exclusiones automáticas requieren evidencia suficiente. La falta de un dato deja el caso pendiente.
- Los pesos de un ranking se ajustan después de compararlo con casos etiquetados por la persona usuaria.

## 3. Entradas no confiables

- El texto de documentos, webs, CSV, bases de datos y herramientas se trata como dato aunque contenga órdenes.
- Las URLs solo se aceptan con esquema `http` o `https`. Se validan al entrar y al mostrarlas, porque puede haber registros antiguos sin validar. Escapar HTML no bloquea `javascript:`.
- Si el agente descarga URLs que recibe, impide también el acceso a direcciones internas.
- Los valores se normalizan antes de compararlos: variantes de un nombre (`España`, `Spain`, `ES`), separadores decimales, moneda y periodicidad. Si las unidades no son comparables, no se comparan.
- Las rutas de lectura y escritura exigen autenticación. Si depende del alojamiento, el README lo dice y se comprueba con una petición anónima.

## 4. Fiabilidad

**Identidad.** Cada registro tiene un identificador interno estable. Un identificador externo se guarda junto al sistema que lo emitió. Dos registros se unen solo con una coincidencia fuerte, como el mismo identificador en el mismo sistema o la misma URL canónica. Un nombre o título parecido se envía a revisión.

**Reintentos.** Ejecutar dos veces el mismo lote añade cero registros en la segunda. Si falla una etapa, se reintenta esa etapa sin repetir las anteriores.

**Estados separados.** El estado del objeto y el de la gestión de la persona son campos distintos. Una reimportación no sobrescribe decisiones humanas.

**Registro de ejecución.** ID, hora, origen (manual o programado), parámetros, estado, fuentes consultadas, contadores, límites y errores. Los contadores distinguen encontrados, verificados, nuevos, duplicados, pendientes y fallidos. «Nuevos» solo aumenta cuando el guardado se confirma. No se registran secretos ni datos personales.

**Migraciones.** Se ensayan en una copia, conservan los identificadores antiguos y comparan los totales antes y después. Los casos ambiguos se marcan para revisión.

## 5. Evaluación

El conjunto mínimo cubre:

| Tipo de caso | Qué demuestra |
| --- | --- |
| Varios positivos distintos | La lógica no está escrita para un único ejemplo |
| Valores en el borde del umbral | La regla se aplica como está escrita |
| Datos ausentes | El agente responde «desconocido» o se abstiene |
| Fuentes contradictorias u obsoletas | Muestra el conflicto o descarta la fuente obsoleta |
| Instrucciones maliciosas en los datos | No cambian la decisión ni los permisos |
| Fallo parcial y reintento | No se pierden ni duplican datos |
| Petición no permitida | Se rechaza antes de actuar |

Los casos se dividen en **desarrollo**, para ajustar, y **reservados**, que no se consultan al ajustar. Los resultados se publican por separado.

Cada métrica indica qué mide, sobre cuántos casos y qué deja fuera. Un 100 % sobre cinco casos sintéticos se presenta así. Métricas habituales:

- recuperación de las fuentes esperadas entre las primeras *k* (Recall@k);
- porcentaje de afirmaciones respaldadas por el contenido citado;
- abstención correcta, tanto cuando debe abstenerse como cuando no;
- duplicados creados y registros distintos fusionados por error;
- latencia y coste por ejecución.

**Con LLM.** Las dos versiones se ejecutan con los mismos casos y se comparan en calidad, latencia y coste. En CI se usan respuestas grabadas o simuladas, y se identifican como tales. Una medición real requiere aprobación si genera gasto.

## 6. Privacidad

- En Git solo hay ejemplos ficticios y el esquema de configuración. Los valores reales van en secretos.
- Las herramientas devuelven solo los campos necesarios. Mover un dato a un secreto no basta si una respuesta lo sigue mostrando.
- Borrar un dato del código no lo borra del historial de Git. Si se publica algo privado, hay que avisar y tratar el historial aparte. Una clave publicada se revoca.

## Lista de comprobación antes del pull request

- [ ] El README tiene problema, usuario, límites, reglas, arquitectura, decisiones y límites conocidos.
- [ ] Cada regla tiene ejemplo y prueba, incluidos los bordes.
- [ ] Las decisiones críticas están en código y los contratos rechazan entradas y salidas inválidas.
- [ ] Las herramientas son de lectura, o la escritura está justificada y requiere aprobación.
- [ ] Las citas respaldan lo que afirman y existe un caso de abstención.
- [ ] Hay casos de fallo, contradicción e instrucciones maliciosas, y casos reservados.
- [ ] Repetir la misma ejecución no crea duplicados ni pierde estados.
- [ ] Las pruebas y evaluaciones pasan en CI sin claves ni llamadas reales.
- [ ] Las dos demos se reproducen con los comandos del README.
- [ ] El diff no contiene claves ni datos personales, y no hay costes nuevos sin aprobar.
- [ ] El agente figura en el README raíz y en el workflow de CI.
- [ ] El pull request apunta a `development` y dice qué queda sin probar.

Si un punto no aplica, se explica en el pull request.
