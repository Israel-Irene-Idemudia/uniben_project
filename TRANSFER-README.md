# SKHOLAR Django development transfer

Fresh-root snapshot of `skholar-world-dev` at `30e6656` with app source, migrations, templates, tests, pinned dependencies and reviewed development docs. Excludes private Git history, generated static files, deployment triggers, uploads, question banks and destructive maintenance scripts. PostgreSQL guard tests use reserved synthetic targets.

Use Python 3.11 and an existing trusted dependency cache or approved installation of `requirements.txt`. From the extracted root, run:

```powershell
python tools/release/validate.py --api-inventory docs/design/frontend-integration.md
python tools/release/validate.py common.tests.test_release_contracts
python manage.py check --settings=uniben_portal.settings_transfer_local
python manage.py migrate --noinput --settings=uniben_portal.settings_transfer_local
python manage.py runserver 127.0.0.1:8000 --noreload --settings=uniben_portal.settings_transfer_local
```

The explicit transfer settings ignore existing deployment configuration, use a fresh SQLite file, local media and in-memory email, and generate a disposable secret on each new process. Use synthetic student accounts only. The registry migrations and test suite supply starting fixtures; do not seed sample data from the old repository. Sign in again after restarting. Use the frontend's existing FHR1 synthetic flows before testing writes. The portable SQLite run does not verify provider quotas, S3/cloud storage, PG concurrency, pgvector, real AI or authorized staging. Keep features off until the operator clears their staging flags, credentials, rights and adapters.

Do not use the deployment Dockerfile startup to test this checkout. It is retained for architecture review and runs migrations before Gunicorn. Deploy only under a separately approved plan. Use `.env.example` for names and keep real values in the operator's secret store.
