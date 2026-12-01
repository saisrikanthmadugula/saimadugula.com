# saimadugula.com — Personal Website

Minimalist, WCAG 2.2 AA/AAA accessible static personal website for **Sai Srikanth Madugula**, built for zero-cost hosting on **GitHub Pages** (`saisrikanthmadugula/saimadugula.com`) with custom domain DNS on **Hostinger**.

## Highlights
- **Zero-framework static architecture:** Pure HTML5, CSS3, and ES6 JavaScript.
- **9-Language Switcher:** Top-right dropdown supporting English (`en`), Spanish (`es`), French (`fr`), German (`de`), Chinese Mandarin (`zh`), Japanese (`ja`), Korean (`ko`), Hindi (`hi`), and Telugu (`te`). Academic paper titles remain in English for exact citations.
- **Light & Dark Mode:** Warm alabaster light theme (`#F7F6F2`) and obsidian dark theme (`#111317`), synchronized with `blog.saimadugula.com` via `localStorage`.
- **Automated Research Sync:** Weekly GitHub Action (`scripts/sync_research.py`) syncing arXiv, deterministic alphaXiv links, ORCID works, and OpenAlex citation counts directly to `main`, automatically triggering a live GitHub Pages deployment.
- **SEO & AEO Ready:** Schema.org JSON-LD `@graph`, Open Graph / Twitter metadata, `robots.txt`, `sitemap.xml`, and `llms.txt`.

## Directory Layout
- `public/` — Deployed static website root (`index.html`, `styles.css`, `script.js`, `CNAME`, `.nojekyll`, `assets/`, `data/`).
- `data/manual_publications.json` — Author-curated research entries, summaries, and code repository links.
- `scripts/sync_research.py` — Standard-library Python script that merges arXiv, alphaXiv, ORCID, and OpenAlex into `public/data/publications.json`.
- `.github/workflows/deploy-pages.yml` — Automated GitHub Pages build & deploy workflow.
- `.github/workflows/sync-research.yml` — Automated weekly research sync workflow (auto-commits to `main`).

See `DEPLOY_GITHUB_PAGES.md` and `HOSTINGER_DNS_GUIDE.md` for full setup instructions.
