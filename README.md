# template-chat

A modern chatbot: FastAPI backend (`backend/`) + Vite/React frontend (`frontend/`)
with token streaming over Server-Sent Events.

## Quick start

```bash
# terminal 1
cd backend && uv sync && uv run uvicorn app.main:app --reload

# terminal 2
cd frontend && npm install && npm run dev
```

Open http://localhost:5173. The backend uses a placeholder echo provider — see
`backend/README.md` to wire up a real LLM.

## Container images

The Jenkinsfile builds single-platform images and publishes them to GHCR on pushes to `main`
and `v*` tags. Main builds publish both `latest` and `sha-<7-character-commit>` tags; version
builds publish the version and `sha-<7-character-commit>` tags:

- `ghcr.io/<owner>/<repo>-backend` – FastAPI on port 8000
- `ghcr.io/<owner>/<repo>-frontend` – unprivileged nginx on port 8080 serving the static build
  and proxying `/api` to `BACKEND_URL` (default `http://backend:8000`)

Configure a Jenkins username/password credential named `ghcr-credentials` with a GitHub
username and a token with package write access. The Jenkins Kubernetes cluster must allow the
privileged Docker-in-Docker sidecar used only by eligible image-publishing builds. This stage
publishes images only; it does not deploy them.

```bash
docker network create chat
docker run -d --name backend --network chat ghcr.io/<owner>/<repo>-backend
docker run -d --network chat -p 8080:8080 ghcr.io/<owner>/<repo>-frontend
```

## Deployment

Kubernetes deployment is separate from the Jenkins image-publishing stage. The optional
`.github/workflows/onboarding.yaml` workflow onboards the app onto
[`pslabs2/infra`](https://github.com/pslabs2/infra)'s Argo CD app of apps, using
`deploy/values.yaml` and the ingress host `<repo>.pukarsubedi.com`. It listens for a successful
GitHub Actions workflow named `CD` on `main` (or can be run manually). It needs the
`INFRA_APP_CLIENT_ID` variable and `INFRA_APP_PRIVATE_KEY` secret (a GitHub App with
contents write on infra), or an `INFRA_TOKEN` secret. It only runs once; afterwards edit
`apps/<repo>/values.yaml` in the infra repo.
