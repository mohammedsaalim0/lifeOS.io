"""
WSGI config for lifeos project.
"""

import os
from pathlib import Path

from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'lifeos.settings')

application = get_wsgi_application()

# If running on Vercel without an external DATABASE_URL, initialize /tmp SQLite on cold start.
if os.environ.get('VERCEL') and not (os.environ.get('DATABASE_URL') or os.environ.get('POSTGRES_URL')):
    tmp_db = Path('/tmp/lifeos.sqlite3')
    if not tmp_db.exists():
        from django.core.management import call_command

        call_command('migrate', interactive=False, verbosity=0)

app = application
