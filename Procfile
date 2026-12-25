# Practice Lab public demo deployment
# This entry point disables code execution and PowerShell. Do not deploy app:app.
web: gunicorn wsgi:app --bind 0.0.0.0:${PORT:-8080}
