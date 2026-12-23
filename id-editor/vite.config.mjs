import { defineConfig } from 'vite'
import { readFileSync } from 'node:fs'

const notices = ['react', 'react-dom', 'scheduler', 'lucide-react'].map(name => {
  return name + '\n' + readFileSync('node_modules/' + name + '/LICENSE', 'utf-8')
}).join('\n\n')

export default defineConfig({
  esbuild: { jsx: 'automatic' },
  define: { 'process.env.NODE_ENV': JSON.stringify('production') },
  build: {
    target: 'es2022',
    emptyOutDir: false,
    outDir: 'web',
    rollupOptions: {
      input: 'id-editor/register.tsx',
      preserveEntrySignatures: 'strict',
      external: ['../../scripts/app.js', '../../scripts/api.js'],
      output: {
        entryFileNames: 'basement_id_editor.js',
        banner: '/*! Built from id-editor and selectors with npm run build:ids\n' + notices + '\n*/',
      }
    },
  },
})
