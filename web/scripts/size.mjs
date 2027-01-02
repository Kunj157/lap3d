// Stops the build when the page gets too heavy. Sizes are after gzip, as the visitor loads them.
import { readdirSync, readFileSync } from 'node:fs'
import { gzipSync } from 'node:zlib'

const KB = 1024
const LIMITS = [
  { name: 'first JavaScript', limit: 80 * KB, files: (f) => /^assets\/index-.*\.js$/.test(f) },
  { name: 'all JavaScript', limit: 260 * KB, files: (f) => f.endsWith('.js') },
  { name: 'laps', limit: 3000 * KB, files: (f) => f.endsWith('.scene') },
]
const all = readdirSync('dist', { recursive: true }).map((f) => f.replaceAll('\\', '/'))
let heavy = false
for (const { name, limit, files } of LIMITS) {
  const found = all.filter(files)
  if (!found.length) throw new Error(`No file for: ${name}`)
  const size = found.reduce((sum, f) => {
    const data = readFileSync(`dist/${f}`)
    return sum + (f.endsWith('.scene') ? data.length : gzipSync(data).length)
  }, 0)
  const ok = size <= limit
  heavy ||= !ok
  console.log(`${ok ? 'ok   ' : 'HEAVY'} ${name}: ${(size / KB).toFixed(0)} of ${limit / KB} KB`)
}
process.exit(heavy ? 1 : 0)
