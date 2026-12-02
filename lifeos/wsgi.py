"""
WSGI config for lifeos project.
"""

import os
from pathlib import Path

from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'lifeos.settings')

application = get_wsgi_application()


def _ensure_vercel_migrations():
    if not (os.environ.get('VERCEL') or os.environ.get('VERCEL_ENV')):
        return

    from django.core.management import call_command
    from django.db import DatabaseError, connection

    has_db_url = bool(os.environ.get('DATABASE_URL') or os.environ.get('POSTGRES_URL'))
    if not has_db_url:
        tmp_db = Path('/tmp/lifeos.sqlite3')
        if not tmp_db.exists():
            call_command('migrate', interactive=False, verbosity=0)
        return

    def _is_migrated() -> bool:
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT COUNT(*) FROM django_migrations "
                    "WHERE (app = 'core' AND name = '0002_chatmessage') "
                    "OR (app = 'accounts' AND name = '0002_userprofile_ai_api_key_userprofile_ai_model_and_more')"
                )
                row = cursor.fetchone()
                return row is not None and row[0] >= 2
        except DatabaseError:
            return False

    if _is_migrated():
        return

    with connection.cursor() as cursor:
        cursor.execute('SELECT pg_advisory_lock(84729103)')
    try:
        if not _is_migrated():
            call_command('migrate', interactive=False, verbosity=0)
    finally:
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_advisory_unlock(84729103)')


_ensure_vercel_migrations()

app = application
