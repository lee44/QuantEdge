# Unraid deployment without Community Applications

QuantEdge can run its Next.js frontend and FastAPI backend in one custom container. PostgreSQL and Redis remain separate services that you provide. This image publishes the web UI on port `3000` and the API/WebSocket service on port `8000`.

## 1. Prepare appdata and configuration

Create `/mnt/user/appdata/quantedge` on Unraid. Store a file named `quantedge.env` there with these values, replacing the database and Redis hostnames, passwords, and email:

```dotenv
APP_ENV=staging
TRADING_MODE=simulation
LIVE_TRADING_ENABLED=false
SESSION_COOKIE_SECURE=false
CORS_ORIGINS=http://192.168.1.111:3000
DATABASE_URL=postgresql+psycopg://quantedge:REPLACE_PASSWORD@YOUR_POSTGRES_HOST:5432/quantedge
REDIS_URL=redis://YOUR_REDIS_HOST:6379/0
BOOTSTRAP_ADMIN_EMAIL=you@example.com
BOOTSTRAP_ADMIN_PASSWORD=REPLACE_WITH_A_LONG_UNIQUE_PASSWORD
CREDENTIAL_ENCRYPTION_KEY=REPLACE_WITH_A_FERNET_KEY
```

Generate a Fernet key using Python on a trusted computer:

```sh
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Keep this env file private and back it up securely. The bootstrap credentials are for the first startup only; create the owner, then remove the bootstrap email and password from the env file and restart the container. Keep the encryption key stable or previously saved credentials will no longer decrypt.

If PostgreSQL or Redis runs in another Docker container, `YOUR_POSTGRES_HOST` and `YOUR_REDIS_HOST` must resolve from the QuantEdge container. Put the containers on a shared Docker network or use an address reachable from the Unraid host. Start PostgreSQL first, create the `quantedge` database/user, and start Redis if configured. The application applies Alembic migrations during startup.

## 2. Build the combined image on Unraid

Copy or clone this repository onto Unraid, then open its terminal and run:

```sh
cd /path/to/QuantEdge
docker build -f Dockerfile.unraid -t quantedge:local .
```

This builds the web UI with the API URL set to `http://192.168.1.111:8000/api/v1`. That URL is compiled into the frontend, so rebuild if the Unraid address changes. The browser must be able to reach both published ports.

## 3. Start the container

```sh
docker run -d \
  --name quantedge \
  --restart unless-stopped \
  --env-file /mnt/user/appdata/quantedge/quantedge.env \
  -p 3000:3000 \
  -p 8000:8000 \
  quantedge:local
```

Open `http://192.168.1.111:3000`. Check startup with `docker logs -f quantedge`; the container exits if database migrations fail or either app process stops. To update, rebuild the image, then recreate the container with the same command. Do not remove PostgreSQL's data volume during updates.

## Security and runtime notes

- This setup is intended for an isolated LAN. It uses `APP_ENV=staging` and non-secure cookies to work over HTTP. Do not expose it to the internet in this configuration. For HTTPS, terminate TLS with your reverse proxy, set `APP_ENV=production`, `SESSION_COOKIE_SECURE=true`, and update `CORS_ORIGINS` to the exact HTTPS UI origin, then rebuild the image with the HTTPS API URL.
- Keep `TRADING_MODE=simulation` and `LIVE_TRADING_ENABLED=false`. This deployment does not enable live trading.
- There is one QuantEdge container, but it runs two supervised processes and publishes two ports. PostgreSQL and Redis are external dependencies, not included in the image.
- Docker Compose is not required. The commands above use Unraid's Docker CLI directly; Unraid's official documentation describes its Docker support and Compose limitation at <https://docs.unraid.net/unraid-os/using-unraid-to/run-docker-containers/overview/>.
