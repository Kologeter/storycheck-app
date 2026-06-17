# StoryCheck — frontend

React (CRA + craco) Telegram Mini App for the StoryCheck anonymous Instagram story viewer.

## Stack

- **React 18** with **Create React App** + **craco** (webpack overrides, Node polyfills for TON).
- **antd** UI, **react-router-dom** routing.
- **i18next** / **react-i18next** — en, ru, es, it, ar (auto-detected from Telegram WebApp / browser).
- Payments: **@tonconnect/ui-react** (TON Connect), **Telegram Stars**, **Robokassa**.
- SEO: **react-helmet-async** + JSON-LD, sitemap generation.
- Served in production as static files by **nginx** (see `Dockerfile`).

## Pages

`/` story viewer & search · `/payment` · `/success` · `/fail` · `/contacts` ·
`/terms` · `/privacy` · `/articles`, `/articles/:slug`.

## Setup

```bash
cd frontend
npm install --legacy-peer-deps
cp .env.example .env        # fill in real values
npm start                   # dev server on :3000 (proxies /api/data to the backend)
```

## Build

```bash
npm run build               # production build (with sitemap generation)
npm run build:docker        # build used inside the Docker image
```

## Configuration

All settings come from `REACT_APP_*` environment variables, read centrally in
[`src/config.js`](src/config.js). See [`.env.example`](.env.example):

- `REACT_APP_SITE` — public base URL (SEO, API calls).
- `REACT_APP_BOT_URL`, `REACT_APP_SUPPORT_EMAIL`, `REACT_APP_SUPPORT_TELEGRAM` — contacts shown in the UI.
- `REACT_APP_STRIPE_PUBLISHABLE_KEY`, `REACT_APP_TG_ANALYTICS_*` — optional integrations (empty = disabled).

> CRA inlines `REACT_APP_*` values into the static bundle at build time, so only put
> **public / publishable** values here — never server-side secrets.

Static assets in `public/` (`robots.txt`, `sitemap.xml`, `tonconnect-manifest.json`)
use `https://example.com` as a placeholder domain — replace it with yours, or regenerate
the sitemap with `npm run generate-sitemap` (uses `REACT_APP_SITE`).
