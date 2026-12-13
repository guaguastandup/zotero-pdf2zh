import { readdirSync } from 'node:fs'

function pages(root, prefix = '') {
  return readdirSync(new URL('../' + root + '/' + prefix, import.meta.url), { withFileTypes: true })
    .flatMap(entry => entry.isDirectory()
      ? pages(root, prefix + entry.name + '/')
      : entry.name.endsWith('.md') ? [prefix + entry.name] : [])
}

// The language switcher keeps the current page, including nested FAQ pages.
const zh = new Set(pages('zh'))
const en = new Set(pages('en'))
for (const path of new Set([...zh, ...en])) {
  if (zh.has(path) && en.has(path)) continue
  console.error('Missing translated page: ' + (zh.has(path) ? 'en/' : 'zh/') + path)
  process.exitCode = 1
}
if (!process.exitCode) console.log('Matching Chinese and English pages:', en.size)
