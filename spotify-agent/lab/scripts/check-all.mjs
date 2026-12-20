import { mkdir } from 'node:fs/promises';
import { spawnSync } from 'node:child_process';

// Los scripts comparten módulos temporales: ejecutarlos en orden, no en paralelo.
await mkdir(new URL('../.sites-runtime/', import.meta.url), { recursive: true });
for (const name of ['check-spotify', 'check-model', 'check-save', 'check-api']) {
  const result = spawnSync(process.execPath, [`scripts/${name}.mjs`], { stdio: 'inherit' });
  if (result.error) throw result.error;
  if (result.status !== 0) process.exit(result.status ?? 1);
}
