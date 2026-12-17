# Deploy with GitHub Actions (Docker image)

The workflow in `.github/workflows/deploy.yml`:

- **test** — on every push and pull request. Installs ffmpeg and Python deps, then runs
  `bash verify.sh` (the offline test; no real post).
- **build** — on pushes to `main` (and manual dispatch), only after tests pass. Builds
  the Docker image and pushes it to GitHub Container Registry as
  `ghcr.io/aurora10/ig-bot:latest` and `ghcr.io/aurora10/ig-bot:<commit-sha>`.
- **deploy** — on pushes to `main` (and manual dispatch), only after the build. It
  rsyncs the compose/deploy files to the server, then runs `deploy/docker-up.sh` over
  SSH, which pulls the new image and restarts the worker container.

The worker is a background process: it exposes **no ports** and needs **no Traefik
labels**. Traefik on the server keeps routing the other services as before.

## 1. Prepare the server (once)

The server already has Docker and the Docker Compose plugin. The SSH user must be able
to run Docker (be in the `docker` group, or be root).

- Create the folders, owned by the deploy user:
  ```bash
  sudo mkdir -p /opt/ig-agent/data
  sudo chown -R deploy:deploy /opt/ig-agent
  ```
  If the deploy user is not in the `docker` group yet:
  ```bash
  sudo usermod -aG docker deploy   # log out and back in afterwards
  ```
- Copy the two secret files (they are not in git):
  ```bash
  scp .env deploy@your-server:/opt/ig-agent/.env
  scp accounts.json deploy@your-server:/opt/ig-agent/data/accounts.json
  ssh deploy@your-server 'chmod 600 /opt/ig-agent/.env /opt/ig-agent/data/accounts.json'
  ```
  The container uses `IG_HOME=/data`, so `accounts.json` must be in `data/`. All the
  other state (inbox, queue, done, media, logs…) also lives under `data/`.
- Create an SSH key for GitHub Actions on your laptop:
  ```bash
  ssh-keygen -t ed25519 -C "github-deploy" -f ~/.ssh/ig-deploy -N ""
  cat ~/.ssh/ig-deploy.pub
  ```
  Add that public key to `~/.ssh/authorized_keys` on the server for the deploy user.
- Test it:
  ```bash
  ssh -i ~/.ssh/ig-deploy deploy@your-server 'docker compose version'
  ```

## 2. Let the server pull the image

The image in GHCR is private by default. Choose one:

- **Make the package public:** GitHub → your profile → **Packages** → `ig-bot` →
  **Package settings** → **Change visibility** → Public. Then the server can pull
  without a token.
- **Or keep it private and give the server read access:** create a GitHub token
  (classic PAT with `read:packages`, or a fine-grained token with Packages read), then
  add it to the repo as the secret `GHCR_TOKEN` (and optionally `GHCR_USER`, which
  defaults to the repo owner). On each deploy the workflow logs the server in to GHCR
  before pulling.

## 3. Add GitHub secrets

In the repo: **Settings → Secrets and variables → Actions → New repository secret**:

| Secret | Value |
| --- | --- |
| `SSH_HOST` | Server IP or hostname |
| `SSH_USER` | Deploy user name |
| `SSH_PRIVATE_KEY` | The whole private key file (`~/.ssh/ig-deploy`), including the BEGIN/END lines |
| `SSH_KNOWN_HOSTS` | Output of `ssh-keyscan -H your-server`; if using a nonstandard port, `ssh-keyscan -p PORT -H your-server` |
| `GHCR_TOKEN` | Optional. Required if the image package is private: a GitHub token with `read:packages` |
| `GHCR_USER` | Optional. GitHub username for the token; defaults to the repo owner |
| `SSH_PORT` | Optional; default `22` |
| `DEPLOY_PATH` | Optional; default `/opt/ig-agent` |

## 4. Deploy

Push to `main`, or run the workflow manually: **Actions → Deploy → Run workflow**.

The workflow:

1. runs the offline test;
2. builds and pushes the image (main only);
3. rsyncs the compose and deploy files to `/opt/ig-agent` — `.env`, `data/`,
   `accounts.json` and local state folders are skipped;
4. logs in to GHCR if `GHCR_TOKEN` is set, pulls the new image, and restarts the worker.

## 5. Check

```bash
ssh -i ~/.ssh/ig-deploy deploy@your-server 'cd /opt/ig-agent && docker compose ps'
ssh -i ~/.ssh/ig-deploy deploy@your-server 'cd /opt/ig-agent && docker compose logs -n 50 worker'
```

## Push media from your laptop

In the local `.env`:

```env
IG_REMOTE=deploy@your-server
IG_REMOTE_INBOX=/opt/ig-agent/data/inbox
```

Then:

```bash
./ig push myreel.mp4 --caption "your caption"
```

It copies the file and caption into the server’s `data/inbox/`; the running worker
picks them up automatically.

## Backup

Everything that matters is in `/opt/ig-agent/data/`
(`accounts.json`, `inbox/`, `drafts/`, `queue/`, `done/`, `failed/`, `media/`, `logs/`).
Back up that one folder.
