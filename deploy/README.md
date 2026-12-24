# Deployment configurations

| File | What it is for |
|---|---|
| `docker-compose.yml` | Running the server on a computer you own, with an optional free Cloudflare Tunnel for a public HTTPS address. |
| `render.yaml` | Render. Specifies a **paid** instance with a disk, because Render's free tier has no persistent disk and this server stores accounts in a SQLite file. |

The guide is [docs/deploying.md](../docs/deploying.md).
