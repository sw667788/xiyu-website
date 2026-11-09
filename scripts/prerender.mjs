// 构建期预渲染：把各路由渲染成真实 HTML，写入 dist。
// 配合 vercel.json 的 cleanUrls，/about 直接命中 dist/about.html，不再落到空壳 SPA。
// 用法：node scripts/prerender.mjs   （在 vite build 之后运行）
import fs from 'node:fs'
import path from 'node:path'
import { pathToFileURL } from 'node:url'

const DIST = process.env.DIST_DIR || 'dist'
const SSR_ENTRY = process.env.SSR_ENTRY || path.join('.ssr-build', 'entry-server.js')

// 需要生成静态页的路由（与 src/App.tsx 的路由一致；动态段 /production/:step 逐条展开）
const ROUTES = [
  '/',
  '/about',
  '/products',
  '/production',
  '/production/0',
  '/production/1',
  '/production/2',
  '/production/3',
  '/contact',
]

const tplPath = path.join(DIST, 'index.html')
if (!fs.existsSync(tplPath)) {
  console.error(`[prerender] 找不到 ${tplPath}，请先运行 vite build`)
  process.exit(1)
}
const template = fs.readFileSync(tplPath, 'utf8')

if (!/ <div id="root">\s*<\/div>/.test(template)) {
  console.warn('[prerender] 警告：模板中未找到 <div id="root"></div>，仍继续尝试替换')
}

const mod = await import(pathToFileURL(path.resolve(SSR_ENTRY)).href)
const render = mod.render
if (typeof render !== 'function') {
  console.error('[prerender] SSR 入口未导出 render()')
  process.exit(1)
}
const getSEO = typeof mod.getSEO === 'function' ? mod.getSEO : () => null

const escapeAttr = (s) =>
  String(s)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')

// 把 head 里的标题/描述换成该页自己的文案，避免全站 title 完全相同
function applySEO(html, seo) {
  if (!seo) return html
  const title = escapeAttr(seo.title)
  const desc = escapeAttr(seo.description)
  let out = html

  const replaceMeta = (pattern, value) => {
    out = out.replace(pattern, (m) => m.replace(/content="[^"]*"/, `content="${value}"`))
  }

  out = out.replace(/<title>[^<]*<\/title>/, `<title>${title}</title>`)
  replaceMeta(/<meta\s+name="description"\s+content="[^"]*"\s*\/?>/, desc)
  replaceMeta(/<meta\s+name="keywords"\s+content="[^"]*"\s*\/?>/, escapeAttr(seo.keywords || ''))
  replaceMeta(/<meta\s+property="og:title"\s+content="[^"]*"\s*\/?>/, title)
  replaceMeta(/<meta\s+property="og:description"\s+content="[^"]*"\s*\/?>/, desc)
  replaceMeta(/<meta\s+name="twitter:title"\s+content="[^"]*"\s*\/?>/, title)
  replaceMeta(/<meta\s+name="twitter:description"\s+content="[^"]*"\s*\/?>/, desc)

  return out
}

let count = 0
for (const route of ROUTES) {
  let appHtml = ''
  try {
    appHtml = render(route)
  } catch (e) {
    console.error(`[prerender] 渲染 ${route} 失败：`, e)
    process.exit(1)
  }
  const html = applySEO(
    template.replace(/(<div id="root">)\s*(<\/div>)/, `$1${appHtml}$2`),
    getSEO(route),
  )

  if (route === '/') {
    fs.writeFileSync(path.join(DIST, 'index.html'), html)
  } else {
    const out = path.join(DIST, route.replace(/^\//, '') + '.html')
    fs.mkdirSync(path.dirname(out), { recursive: true })
    fs.writeFileSync(out, html)
  }
  count++
}

console.log(`[prerender] 已生成 ${count} 个静态页：${ROUTES.join(', ')}`)
