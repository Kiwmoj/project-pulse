# Deployment configurations

| File | What it is for |
|---|---|
| `docker-compose.yml` | Running the server on a computer you own, with an optional free Cloudflare Tunnel for a public HTTPS address. |
| `render.yaml` | Render. Specifies a **paid** instance with a disk, because Render's free tier has no persistent disk and this server stores accounts in a SQLite file. |

**Fly.io's `fly.toml` is not here — it is in [`../server/`](../server/fly.toml).**

That is not untidiness. Fly builds with the directory containing `fly.toml` as
the Docker build context, and the Dockerfile copies `requirements.txt` and
`pulse_server/` from it. Keeping `fly.toml` in this folder made `fly deploy`
fail on the first `COPY`, complaining about a file that is plainly right
there. Compose can point at another context explicitly, which is why
`docker-compose.yml` can live here and Fly's configuration cannot.

The guide is [docs/deploying.md](../docs/deploying.md).
