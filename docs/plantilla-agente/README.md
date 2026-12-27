<!-- Copia este archivo a la carpeta del agente. Sustituye los textos entre corchetes y borra los comentarios. Criterios: docs/guia-agentes.md -->

# [Nombre del agente]

[Una frase: qué decide o produce, para quién y a partir de qué datos.]

**Estado:** [prototipo local | en pruebas | publicado]. [Qué se ha comprobado y qué falta.]

## Problema y usuario

- **Usuario:** [quién lo utiliza y en qué momento]
- **Problema:** [qué le cuesta hoy]
- **Resultado útil:** [qué puede hacer con la salida]

## Límites

- **Hace:** [...]
- **No hace:** [...]
- **Requiere aprobación humana:** [acciones, o «ninguna: solo lee»]
- **Se abstiene cuando:** [...]

## Reglas

| ID | Regla | Entrada de ejemplo | Salida esperada | Prueba |
| --- | --- | --- | --- | --- |
| R1 | [regla, indicando si el valor exacto del umbral cuenta] | [...] | [...] | [nombre de la prueba] |
| R2 | [dato ausente] | [...] | `desconocido` o abstención | [...] |
| R3 | [instrucción maliciosa en los datos] | [...] | [la decisión no cambia] | [...] |

## Arquitectura

[Recorrido de los datos, de la entrada a la salida.]

| Paso | Lo resuelve | Motivo |
| --- | --- | --- |
| [Validar la entrada] | Código | [...] |
| [Interpretar o redactar] | [LLM o código] | [...] |
| [Decidir] | Código | [...] |

**Contratos:** [archivo donde se definen la entrada y la salida]

| Herramienta | Lee o escribe | Permiso o aprobación |
| --- | --- | --- |
| [...] | Lee | [...] |

**Registro de ejecución:** [dónde se guarda, qué campos incluye y cómo se identifica un registro para no duplicarlo]

## Instalación

```bash
[comandos]
```

Configuración privada: [variables necesarias, sin valores]. Coste: [ninguno, o estimación y quién lo aprueba].

## Demo con resultado correcto

```bash
[comando, sin claves]
```

[Salida resumida y por qué es correcta.]

## Demo con abstención

```bash
[comando, sin claves]
```

[Salida resumida y qué evidencia faltaba.]

## Evaluación

```bash
[comandos de pruebas y evaluación]
```

| Métrica | Qué mide | Casos de desarrollo | Casos reservados |
| --- | --- | --- | --- |
| [...] | [...] | [resultado y número de casos] | [resultado y número de casos] |

[Si hay LLM: comparación con la versión determinista en calidad, latencia y coste, indicando si las respuestas son reales o simuladas.]

**Sin probar:** [...]

## Decisiones

| Decisión | Alternativa descartada | Motivo |
| --- | --- | --- |
| [...] | [...] | [...] |

## Limitaciones conocidas

- [...]
