# Fast React Terminal Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use $superpower-subagents (recommended) or $superpower-executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking via update_plan.

**Goal:** Add a parallel React/FastAPI-style web architecture that makes AQuant navigation feel instant while preserving the current Streamlit app.

**Architecture:** Create a Vite React frontend under `web/` and extend `src/aquant/live_api.py` with JSON endpoints. Docker Compose runs the old Streamlit app, the API, and the new static frontend side by side.

**Tech Stack:** Python standard library HTTP server, existing AQuant modules, React, Vite, TypeScript, Nginx static serving in Docker.

---

### Task 1: API Surface

**Files:**
- Modify: `src/aquant/live_api.py`
- Modify: `tests/test_live_api.py`

- [ ] Add endpoints for health, market overview, hot stocks, portfolio summary, strategies, and symbol search.
- [ ] Keep all responses UTF-8 JSON.
- [ ] Return fallback content quickly if external providers fail.
- [ ] Add tests for each endpoint helper.

### Task 2: React Frontend

**Files:**
- Create: `web/package.json`
- Create: `web/index.html`
- Create: `web/src/App.tsx`
- Create: `web/src/main.tsx`
- Create: `web/src/styles.css`
- Create: `web/tsconfig.json`
- Create: `web/vite.config.ts`

- [ ] Implement local browser navigation.
- [ ] Fetch API data per panel.
- [ ] Show skeleton/fallback states instead of blocking the whole page.
- [ ] Make desktop and mobile layouts responsive.

### Task 3: Docker Integration

**Files:**
- Create: `web/Dockerfile`
- Create: `web/nginx.conf`
- Modify: `docker-compose.yml`
- Modify: `.gitignore`

- [ ] Add `aquant_web` service on `127.0.0.1:8503`.
- [ ] Proxy `/api/` from the web container to `aquant_api:8502`.
- [ ] Keep existing `aquant` and `aquant_api` services unchanged except required environment fields.

### Task 4: Verification And Deployment

**Files:**
- Modify only if tests reveal issues.

- [ ] Run Python tests.
- [ ] Run `npm install` and `npm run build` in `web/`.
- [ ] Build Docker Compose locally if possible.
- [ ] Upload changes to `/home/ubuntu/aquant`.
- [ ] Rebuild and restart server containers.
- [ ] Verify `aquant_web`, `aquant_api`, and legacy `aquant` are running.
