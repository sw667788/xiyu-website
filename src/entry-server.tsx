// 构建期 SSR 入口：把某个 URL 渲染成 HTML 字符串，供 prerender 脚本生成静态页。
// 仅在 Node 构建期执行，不进浏览器包。
import { renderToString } from 'react-dom/server'
import { StaticRouter } from 'react-router-dom'
import App from './App'
import zh from './i18n/zh'

export function render(url: string): string {
  return renderToString(
    <StaticRouter location={url}>
      <App />
    </StaticRouter>
  )
}

export interface SEOMeta {
  title: string
  description: string
  keywords: string
}

// 预渲染期写入各静态页 <head> 的 SEO 信息（文案与页面内 useSEO 调用保持一致）
const STATIC_SEO: Record<string, SEOMeta> = {
  '/': {
    title: zh.seo.home.title,
    description: zh.seo.home.description,
    keywords: zh.seo.home.keywords,
  },
  '/about': {
    title: zh.seo.about.title,
    description: zh.seo.about.description,
    keywords: zh.seo.about.keywords,
  },
  '/products': {
    title: zh.seo.products.title,
    description: zh.seo.products.description,
    keywords: zh.seo.products.keywords,
  },
  '/production': {
    title: zh.seo.production.title,
    description: zh.seo.production.description,
    keywords: zh.seo.production.keywords,
  },
  '/contact': {
    title: zh.seo.contact.title,
    description: zh.seo.contact.description,
    keywords: zh.seo.contact.keywords,
  },
}

export function getSEO(url: string): SEOMeta | null {
  const pathname = (url.split('?')[0] || '/').replace(/\/+$/, '') || '/'

  const detail = pathname.match(/^\/production\/(\d+)$/)
  if (detail) {
    const idx = Number(detail[1])
    const process = zh.production.process[idx]
    if (!process) return null
    return {
      title: `${process.fullTitle} | 稀榆纺织 - 业务流程`,
      description: process.fullDesc.slice(0, 120),
      keywords: `${process.step},面料贸易流程,${zh.seo.production.keywords}`,
    }
  }

  return STATIC_SEO[pathname] || null
}
