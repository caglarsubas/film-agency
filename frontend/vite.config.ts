import { defineConfig } from 'vite'
import { readFileSync } from 'node:fs'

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
  plugins: [{
    name: 'include-geist-license',
    generateBundle() {
      this.emitFile({
        type: 'asset', fileName: 'assets/Geist-LICENSE.txt',
        source: readFileSync('node_modules/geist/LICENSE.txt', 'utf8'),
      })
    },
  }],
})
