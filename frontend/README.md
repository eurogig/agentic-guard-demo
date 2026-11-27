# Frontend

The frontend is a React and TypeScript single-page application built with
Vite. It contains the public landing page and chat widget, plus the
authenticated admin console. The backend API is served separately by FastAPI.

For the full application overview and local setup, start with the root
[README](../README.md). For frontend development, from this directory run:

```bash
npm ci
npm run dev
```

Vite serves the app at <http://localhost:5173> and proxies `/api` requests to
the backend at `http://localhost:8010` (see `vite.config.ts`). Start the
backend separately from `../backend` for API-backed pages to work.

Useful commands:

```bash
npm run lint
npm run build
npm run preview
```

`npm run build` runs the TypeScript project build and creates production
assets in `dist/`. `npm run preview` serves that build locally; it does not
replace a production web server.
