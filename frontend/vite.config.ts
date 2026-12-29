import { defineConfig } from 'vite'
import { existsSync, lstatSync, readdirSync, readFileSync } from 'node:fs'
import { createHash } from 'node:crypto'
import { basename } from 'node:path'
import manifest from './src/brand-manifest.json'

const brandRoot = 'src/brand-local'
const assets = Object.entries(manifest)
const branded = existsSync(brandRoot)
if (branded) {
  const dir = brandRoot + '/brand'
  if (!lstatSync(brandRoot).isDirectory() || readdirSync(brandRoot).join() !== 'brand' ||
      !lstatSync(dir).isDirectory() || readdirSync(dir).length !== assets.length ||
      !assets.every(([name, digest]) => {
        const file = dir + '/' + basename(name)
        return lstatSync(file).isFile() && createHash('sha256').update(readFileSync(file)).digest('hex') === digest
      })) {
    throw new Error('Check the local Pictal asset bundle before building.')
  }
}
const brandHead = `
<link rel="icon" type="image/svg+xml" href="/brand/pictal-symbol-ink.svg">
<style>
  @font-face {font-family: Inter; src:url(/brand/Inter-Regular.woff2) format('woff2'); font-weight:400; font-display:swap}
  @font-face {font-family: Inter; src:url(/brand/Inter-Medium.woff2) format('woff2'); font-weight:500; font-display:swap}
  @font-face {font-family: 'Instrument Serif'; src:url(/brand/InstrumentSerif-Regular.ttf) format('truetype'); font-weight:400; font-display:swap}
</style>`

export default defineConfig({
  build: {
    assetsInlineLimit: 0,
    rollupOptions: {
      onwarn(warning, report) {
        // This build runs entirely in the browser. The React server-component
        // boundary in Framer Motion does not apply here.
        if (warning.code === 'MODULE_LEVEL_DIRECTIVE' && warning.message.includes('use client')) return
        report(warning)
      },
    },
  },
  publicDir: branded ? brandRoot : false,
  define: { __PICTAL_ASSETS__: JSON.stringify(branded) },
  plugins: [{
    name: 'pictal-local-brand',
    generateBundle() {
      this.emitFile({type: 'asset', fileName: 'theme-init.js', source: readFileSync('theme-init.js')})
    },
    transformIndexHtml(html) {
      return branded ? html.replace('</head>', brandHead + '</head>') : html
    },
  }],
})
