const fs = require('node:fs')
const path = require('node:path')

const distDir = path.resolve(__dirname, '..', 'dist')
const htmlPath = path.join(distDir, 'map-frame.html')
const scriptPath = path.join(distDir, 'assets', 'map-frame.js')

const html = fs.readFileSync(htmlPath, 'utf8')
const script = fs.readFileSync(scriptPath, 'utf8').replaceAll('</script', '<\\/script')
const inlined = html.replace(
  /<script type="module" crossorigin src="\.\/assets\/map-frame\.js"><\/script>/,
  `<script>${script}</script>`
)

if (inlined === html) {
  throw new Error('map frame bundle tag was not found')
}

fs.writeFileSync(htmlPath, inlined)
fs.rmSync(scriptPath)
