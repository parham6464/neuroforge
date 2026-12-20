---
title: Web performance and technical SEO fundamentals
url: https://web.dev/articles/vitals
publisher: web.dev and Google Search Central
category: web
---
## Core Web Vitals
Google's Core Web Vitals focus on loading, interactivity and visual stability: LCP (Largest Contentful Paint) measures when the main content is rendered, INP (Interaction to Next Paint) measures responsiveness to user input, and CLS (Cumulative Layout Shift) measures unexpected movement. Targets commonly cited are LCP within 2.5 seconds, INP within 200 milliseconds and CLS below 0.1 at the 75th percentile of real user visits. Field data (real users) and lab data (synthetic tests) answer different questions; Lighthouse scores do not replace field data.

## Rendering strategy and crawlability
Server-side rendering (SSR) or static generation delivers meaningful HTML to crawlers and to users with slow JavaScript. Single-page applications can rank, but need correct pre-rendering or SSR and careful metadata handling. Ensure each public page has one canonical URL, a unique title and meta description, semantic headings, descriptive alt text on meaningful images, and internal links with real anchor text. Avoid blocking crawlers with robots.txt or accidental authentication walls, and keep important content out of client-only modals.

## Structured data, sitemaps and indexing
Structured data (JSON-LD such as Article, Product, FAQPage, BreadcrumbList) helps search engines understand pages, but it must match visible content and follow Google's structured-data policies. Sitemaps list canonical indexable URLs; they are a discovery hint, not a guarantee of indexing. After publishing, request indexing in Search Console and check coverage reports later. Never claim a page is indexed merely because it was submitted.

## Media and delivery
Serve images in modern formats (WebP or AVIF) at responsive sizes with width and height attributes to prevent layout shift. Use a CDN for static assets, cache immutable assets with hashed names, and compress HTML/JS responses. Third-party scripts are often the largest performance cost: load only what is needed and defer non-critical code.
