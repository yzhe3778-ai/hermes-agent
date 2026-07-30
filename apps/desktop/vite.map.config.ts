import { defineConfig } from 'vite'
import path from 'path'

export default defineConfig({
  base: './',
  build: {
    emptyOutDir: false,
    outDir: 'dist',
    rolldownOptions: {
      input: path.resolve(__dirname, 'map-frame.html'),
      output: {
        codeSplitting: false,
        entryFileNames: 'assets/map-frame.js'
      }
    }
  }
})
