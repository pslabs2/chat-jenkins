# chat-jenkins

A chatbot with a FastAPI backend and a React/Vite frontend. The default provider
is a placeholder echo provider; see [backend/README.md](backend/README.md) for
how to wire up a real LLM.

## Quick start

```bash
# terminal 1
cd backend && uv sync && uv run uvicorn app.main:app --reload

# terminal 2
cd frontend && npm install && npm run dev
```

Open http://localhost:5173.

## Jenkins CI/CD

The root [Jenkinsfile](Jenkinsfile) uses disposable Kubernetes agents, and no
Docker daemon/socket or deployment kubeconfig. GitHub is the source control
system; Argo CD is the deployment controller.

| Stage | Pull request | Main |
| --- | --- | --- |
| Lint, unit tests, app build | Changed components | Components different from approved images |
| Build and Trivy vulnerability scan | No | Changed release components |
| Publish to GHCR | No | After **all** image scans pass |
| Open/update infrastructure PR | No | After public image verification |
| Deploy | No | Argo CD, after manual infra PR merge |

PRs compare their checked-out revision to the target branch; a change to
Jenkinsfile, ci/ or deploy/ tests both components. If there is no reliable
PR diff, both are tested. On main, each component compares its directory to
the source SHA recorded in the approved infra image tag. The first release
builds both; missing/unknown image revisions rebuild conservatively. Failed or
pending releases are picked up on later main builds. If a newer main commit
arrives, the old build cannot propose a new deployment. CI-only changes do not
publish unchanged application images.

### Jenkins configuration (one time)

Use a Multibranch Pipeline pointed at this repository and the root Jenkinsfile.
Discover main and origin PRs (filter names e.g. `^(main|PR-[0-9]+)$`), with the
PR merge strategy, and subscribe the GitHub webhook to push and pull request
events. Keep the existing `github-credentials` PAT for SCM and status updates.
Required plugins: Pipeline, Kubernetes, Git, GitHub Branch Source, Credentials
Binding, JUnit and Timestamper.

Create these separate Jenkins credentials, ideally scoped to a folder containing
only this trusted job, under Manage Jenkins > Credentials:

| ID | Kind | Value |
| --- | --- | --- |
| `ghcr-publish` | Username with password | GitHub username / classic PAT with `write:packages` (includes read access) |
| `infra-gitops` | Secret text | Fine-grained PAT scoped to `pslabs2/infra`, Contents read/write and Pull requests read/write |

GitHub Packages requires a classic PAT for external clients; no broad repo
scope is needed just to publish public packages. Authorize any required org
SSO/approval, and ensure the account can publish under pslabs2 and push branches
to infra. Never commit the tokens. Keep the existing Jenkins checkout/status
credential separate. Do not make the release credentials available to untrusted
jobs. Branch conditions alone are not a security boundary: a PR can modify a
Jenkinsfile. Only build PRs from trusted origin contributors in this job; for
untrusted PRs, move release into a separately secured trusted job/controller
and restrict access to its credentials. Protect both main branches.

### First release and manual approval

1. Merge the application CI/CD PR into main.
2. Jenkins runs CI, builds selected images with rootless BuildKit, and scans
   their Docker archives with Trivy. Any HIGH/CRITICAL (including unfixed)
   vulnerability or scan failure blocks publishing and deployment proposals.
   Reports are archived in Jenkins.
3. The images are published as
   `ghcr.io/pslabs2/chat-jenkins-frontend:sha-<full-commit-sha>` and
   `ghcr.io/pslabs2/chat-jenkins-backend:sha-<full-commit-sha>`.
   First publish may create **private** packages. Open the organization
   [packages](https://github.com/orgs/pslabs2/packages), open each package's
   settings and change visibility to **Public**. Rebuild main. Jenkins checks
   anonymous access to the exact published manifest before proposing deployment.
4. Jenkins creates or refreshes a PR in
   [pslabs2/infra](https://github.com/pslabs2/infra) from the dedicated branch
   `jenkins/chat-jenkins-homelab`. The initial PR contains real image
   digests in `apps/chat-jenkins/values.yaml` and an Argo CD Application in
   `clusters/homelab/chat-jenkins.yaml`, using the existing shared chart.
   Subsequent PRs only change the affected components' image tag and digest.
   The existing settings and unchanged image references are preserved.
5. Review the latest PR diff and merge it manually. Do not edit the bot branch:
   it is regenerated from infra/main with a force-with-lease, never a force
   push to main. Later successful builds refresh the same open PR, so review
   again if its head changes. Enable dismissal of stale approvals and required
   review on infra/main as appropriate. If all pending changes are reverted,
   Jenkins closes the obsolete proposal. If deployment settings change during
   the release, rerun main.
6. The Argo CD root app discovers the Application, creates the `chat-jenkins`
   namespace and deploys both components by digest. Check the rollout:

   ```bash
   kubectl -n argocd get application chat-jenkins
   kubectl -n chat-jenkins get pods,svc,httproute
   kubectl -n chat-jenkins rollout status deployment/backend
   kubectl -n chat-jenkins rollout status deployment/frontend
   kubectl -n chat-jenkins port-forward svc/frontend 8080:8080
   curl http://localhost:8080/api/health
   ```

   Run the port-forward and curl in separate terminals. The frontend route is
   configured for `chat-jenkins.pukarsubedi.com` on the shared Traefik Gateway;
   the external DNS/Cloudflare Tunnel route must be configured separately if
   desired. No tunnel, DNS, or application secrets are created by Jenkins.

### Notes and troubleshooting

- Release images target linux/amd64 (the k3d homelab). For ARM/mixed nodes,
  extend the builder and scanner for the additional platforms before deploying.
- Rootless BuildKit uses the native snapshotter, an ephemeral state volume,
  unconfined seccomp/AppArmor in the builder container, and
  `--oci-worker-no-process-sandbox` as in upstream Kubernetes examples.
  It is used only on main. k3d/WSL must support nested user namespaces.
  No privileged container/host Docker socket is configured; if BuildKit cannot
  start, verify node user namespace and security policy support instead of
  enabling privileges blindly.
- Trivy's DB and build caches are ephemeral. Keep scanner/build tools updated;
  the gate does not ignore unfixed vulnerabilities. A blocked build must be
  remediated, not deployed by bypassing the scan.
- If GitHub refuses the push or PR, verify both infra PAT permissions, branch
  rules, repo access and org approval. If GHCR refuses the push, verify the
  classic package PAT and package ownership.
- Jenkins does not wait for the manual merge or claim deployment succeeded;
  Argo CD's sync/health status is the deployment result. To roll back, revert
  the infra image change through a reviewed PR (keep old image digests retained).
- Run the GitOps helper tests locally:
  `python -m pip install -r ci/requirements.txt` in a virtual environment, then
  `python -m unittest discover -s ci -p 'test_*.py'`.
