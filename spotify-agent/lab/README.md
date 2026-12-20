# Copia de desarrollo del laboratorio Spotify

Esta copia incorpora el laboratorio anterior sin identidad del Site, datos
persistidos ni credenciales. `.openai/hosting.json` declara únicamente los
bindings locales; no contiene `project_id` y no permite desplegar sobre el Site
original. No añadir identificadores privados a este repositorio público.

```bash
npm run install:ci
npm run check
npm run typecheck
python scripts/package-spotify-kit.py
npm run build
```

Para desarrollo local: `npm run dev`. La base D1 local necesita la migración
`drizzle/0000_ambiguous_deathstrike.sql`; no copiar datos de producción. Si el
entorno dispone de Wrangler local, aplicar con
`npx wrangler d1 execute DB --local --config dist/server/wrangler.json --file drizzle/0000_ambiguous_deathstrike.sql`
después del build, y ejecutar `npm start` para usar esa configuración. El acceso
sin sesión solo existe en el preview de desarrollo; la API de producción exige
identidad suministrada por Sites. No publicar este servidor directamente sin
configurar su proveedor de identidad y acceso privado.

Los apartados siguientes son la documentación de origen. Sus menciones a QA de
navegador y consultas reales son antecedentes; no acreditan una nueva prueba de
cuenta ni un despliegue de esta copia. El alcance operativo actual está en
[el README del proyecto](../README.md).

---

# Agent Lab

Private, Spanish-language practice journal for the transition from Data Engineering to AI Engineering. Built with React, Vinext and Cloudflare D1 through Sites.

## Product

- Create custom exercises or use three guided practices (tool calling, RAG and agent evaluation).
- Record a hypothesis, implementation, model, prompt, stack and repository/commit for each iteration.
- Record test inputs, expected and actual outputs, outcomes, optional latency in ms and cost in USD.
- Evaluate explicit criteria with evidence; distinguish required and optional criteria.
- Close an iteration to freeze its evidence. Start the next from the previous implementation and case definitions with reset outcomes.
- Compare two iterations, including per-case outcomes, criteria, recorded metrics and implementation details. Warn when case definitions or criteria change.
- Persist records per authenticated user in D1 with revision-based conflict detection. Export a JSON copy.

Agents run in the user's development environment. Evaluation is manual; the application does not call a model or execute pasted code.

## Validation rules

An iteration may close after it has a hypothesis, implementation, learning note, at least one complete observed test, and at least one assessed criterion with evidence. All tests and criteria must have non-pending results. Validation requires >=80% criteria passed, every mandatory criterion passed, and all tests passed. Metrics use only cases with recorded values; missing values are not zeros.

Closed iteration records are immutable on the server. New iterations retain test/criterion IDs for matching but reset all measured outputs and evaluations. Database writes use a revision guard to avoid silently overwriting changes from another tab.

## Runtime and access

Sites manages owner-private access and injects authenticated identity headers. Every data endpoint requires identity in production. The development-only preview identity is excluded by the production build. No client credentials or API keys are needed. D1 binding: `DB`; schema and migration are under `db/` and `drizzle/`.

## Checks

```
node scripts/check-model.mjs
node scripts/check-api.mjs
npx tsc --noEmit
```

Build, preview and publishing use the Sites workflow helpers. Apply the generated SQL migration to the local preview database before browser testing; Sites applies production migrations on deployment.

Browser QA exercised custom exercise creation, an unsuccessful first iteration, successful second iteration, locked fields, reset outcomes, comparison and persistence after reload. Preview-only QA data is separate from production.

## Saving and closing regression fix

Draft saving is independent from the requirements for closing an iteration. The evaluation screen lists every missing requirement and links to its field. A serialized save queue drains edits made during a previous save. Closing first flushes the draft, then persists its closed snapshot before updating the UI or reporting success. Failed saves leave the draft editable; lost acknowledgements are recognized through an exact state/revision check. Schema errors identify the exercise, iteration and field.

Run `node scripts/check-save.mjs` for these regressions. Browser QA confirmed an incomplete second iteration survives reload, missing requirement links focus the matching field, an invalid latency produces a specific error without closing, and valid iterations close only after persistence.

## Spotify Agent guided project

The primary workspace now follows a six-stage Spotify recommender project. Existing exercises and closed iteration snapshots are preserved. Project criteria, imported snapshots, explicit feedback and deterministic reference-suite results are stored in the same per-user versioned payload under an optional spotifyProject key; no database schema change is required.

Native Spotify reads were verified in the ChatGPT conversation. Direct Sites plugin eligibility was unavailable in this environment, so this revision declares no Spotify connector and offers no hosted synchronization. The recommended route hands a criteria-aware brief to the connected ChatGPT conversation, then imports a normalized sample. An optional Python kit provides a real, read-only OAuth PKCE collector for a separately authorized local service. Its OAuth flow was not exercised against a live account; tests use mocks.

The included deterministic reference recommender applies hard filters before affinity/discovery scoring, deduplicates IDs and limits artist concentration. Missing metadata causes conservative abstention for applicable constraints. Context interpretation by an LLM remains a guided implementation milestone. Monitoring in the web app compares compatible imported snapshots; no unattended task was enabled. Synthetic data is labeled and never presented as Spotify listening history.

Additional verification:
- node scripts/check-spotify.mjs
- python -m unittest discover -s starter/spotify-agent -v
- python scripts/package-spotify-kit.py

Browser QA exercised criteria save, strict rejection of secret-bearing imports, synthetic fixtures, the 10-case baseline suite, negative feedback, 50% Jaccard change between compatible fixtures, and creation of a guided phase exercise with prepared tests.
