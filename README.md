MOBICITY - Render-ready package
-------------------------------
1. Push this folder to a GitHub repo.
2. Create a Web Service on Render and connect the repo.
3. Build command: pip install -r requirements.txt
4. Start command: gunicorn mobicity:APP
5. Set env vars if desired: MOBICITY_USER, MOBICITY_PASS, MOBICITY_SECRET, MOBICITY_DB_PATH
