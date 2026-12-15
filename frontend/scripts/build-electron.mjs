// Bundles electron/main.ts and preload.ts to CommonJS with esbuild (shipped with Vite).
import { build } from 'esbuild'
for (const [entry, out] of [['electron/main.ts', 'dist-electron/main.cjs'], ['electron/preload.ts', 'dist-electron/preload.cjs']]) {
  await build({ entryPoints: [entry], bundle: true, platform: 'node', format: 'cjs', external: ['electron'], outfile: out, target: 'node20', logLevel: 'info' })
}
