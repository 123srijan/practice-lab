"""WSGI entry point for a safe hosted demo of Practice Lab."""

from app import app, init_db

# Hosting uses this entry point, which permanently disables arbitrary program
# execution and the PowerShell terminal. Local `python app.py` remains unchanged.
app.config["PUBLIC_DEMO"] = True
init_db()
