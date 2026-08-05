# AQuant Fast React Terminal Design

## Summary

Build a parallel high-speed web experience for AQuant without removing the current Streamlit app. The new experience should make navigation feel instant by moving page switching to the browser and keeping Python work behind explicit API calls.

## Chosen Approach

Use a React/Vite single page app for the new UI and a lightweight Python API process for market/account data. Keep the existing Streamlit app running as the legacy fallback during the migration.

This wins because it fixes the main performance root cause: Streamlit reruns the Python script on every interaction, while a React app changes routes instantly and fetches data only when a panel needs it.

## Scope

The first version focuses on architecture and speed, not a full feature migration.

- Add a new `web/` React app.
- Add API endpoints under the existing `aquant.live_api` process.
- Keep the old Streamlit service available.
- Add Docker services for the new frontend/API path.
- Do not add a new US stock provider in this phase.

## New User Experience

The first React screen has the same product shape as the current system: market dashboard, data center, strategy center, holdings, backtest, diary, and admin areas. Navigation happens locally in the browser. Panels load their data independently and show cached or fallback content immediately.

## Backend API

The API serves JSON for:

- `GET /api/health`
- `GET /api/market-overview`
- `GET /api/hot-stocks`
- `GET /api/portfolio-summary`
- `GET /api/strategies`
- `GET /api/symbol-search?q=...`

The API should reuse existing provider and portfolio modules where possible, and it should return fast fallback responses when remote data is unavailable.

## Data Policy

A-share data continues to use the already configured sources. Free US data sources are deferred; the UI may expose the market switch later, but this phase does not implement a new US data integration.

## Deployment

Run three containers in parallel:

- `aquant`: existing Streamlit app on localhost `8501`
- `aquant_api`: Python JSON API on localhost `8502`
- `aquant_web`: React static frontend on localhost `8503`

Nginx can later point `/` at `aquant_web`, `/api/` at `aquant_api`, and `/old/` at Streamlit. During the first deployment, the service can be verified directly on `8503` through the server reverse proxy after configuration.

## Testing

Add API tests for the new endpoints and build the React app locally. The minimum verification is:

- Python tests pass.
- React production build succeeds.
- Docker compose can build the new services.

## Open Risks

- A complete feature migration will take more work after the shell is stable.
- Real-time market data still depends on third-party latency and rate limits.
- The current domain reverse proxy may need an Nginx config update to expose the new frontend as the default route.
