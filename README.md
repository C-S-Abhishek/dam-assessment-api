# Dam Assessment API

FastAPI backend for the Dam Assessment Portal.

## Required Render environment variables

Set these in **Render → your Web Service → Environment**. Do not commit real values to GitHub.

- `SECRET_KEY`: long, random JWT signing secret (at least 32 random bytes).
- `DATABASE_URL`: Supabase PostgreSQL connection string.
- `ADMIN_USERNAME` and `ADMIN_PASSWORD`: administrator login.
- `INSPECTOR_USERNAME` and `INSPECTOR_PASSWORD`: inspector login.
- `CORS_ORIGINS`: comma-separated exact frontend origins, for example `https://c-s-abhishek.github.io`.

The old credentials embedded in the source are intentionally no longer accepted. Configure the environment variables before deploying this version. If these values are missing, login/database operations return a configuration error rather than using unsafe defaults.

## Deployment

1. Rotate the Supabase database password if it was ever committed to the repository. Update Render's `DATABASE_URL` with the new connection string.
2. Generate a new random `SECRET_KEY` and set it in Render.
3. Set the four login variables in Render. Use unique passwords and do not reuse the old source-code credentials.
4. Confirm `CORS_ORIGINS` matches the actual GitHub Pages origin.
5. Deploy this branch only after the environment variables are configured.
6. Check `/health` for API liveness. It does not test database connectivity.
7. Test admin login, inspector login, loading existing assessments, offline save, sync, and the admin dashboard.

## Performance notes

- The database engine is initialized only when a database endpoint is first used, with connection pre-ping and a small reusable connection pool.
- The login endpoint authenticates against Render environment variables and does not make a database round-trip.
- If the first API request after inactivity is still slow, the Render service may be sleeping/cold-starting. Frontend code cannot eliminate a host cold start; use an always-on Render instance or another always-on host for consistently low latency.

## Security notes

- Never store database credentials, login passwords, or JWT signing secrets in source code.
- Removing a secret from the current version does not remove it from Git history. Rotate every credential that may have been exposed. Consider repository-history cleanup after taking a backup.
