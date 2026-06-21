# SimpliBak frontend

React + TypeScript + Vite single-page app for browsing the SimpliBak clip
archive. Built and served by nginx in Docker (see `Dockerfile` + `nginx.conf`).
See the [root README](../README.md) for full setup and architecture.

## Local dev

```bash
npm install
npm run dev      # Vite dev server
npm run build    # type-check + production build to dist/
```

The app calls the backend via relative paths (`/api`, `/clips`, `/thumbnails`).
In production nginx proxies those to the backend container; for local dev point
them at a running backend (e.g. via a Vite proxy) or run the full Docker stack.
