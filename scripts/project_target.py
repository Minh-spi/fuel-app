"""Fail-closed checks that setup tools target the intended Supabase project."""
import os
from urllib.parse import urlsplit

from backend.db import connection_info


class ProjectTargetError(ValueError):
    """Raised before a database connection when project identity is unclear."""


def _project_ref_from_supabase_url(value):
    host = (urlsplit(value or '').hostname or '').lower()
    suffix = '.supabase.co'
    if not host.endswith(suffix):
        return None
    ref = host[:-len(suffix)]
    return ref if ref and '.' not in ref else None


def _project_ref_from_database_url(value):
    info = connection_info(value)
    host = (info.get('host') or '').lower()
    if host.startswith('db.') and host.endswith('.supabase.co'):
        return host[3:-len('.supabase.co')]

    # Supavisor usernames are commonly postgres.<project-ref> or
    # fuel_runtime.<project-ref>. Never print the URL or username on failure.
    username = info.get('user', '')
    if '.' in username:
        return username.rsplit('.', 1)[1].lower()
    return None


def validate_project_target(expected_ref, *, require_runtime_url=False):
    """Validate configured URLs against an explicitly supplied project ref.

    The caller must invoke this before any connection or write. Requiring the
    ref on the CLI prevents stale ignored .env.local values from being used
    accidentally during first setup of a replacement Supabase project.
    """
    expected = (expected_ref or '').strip().lower()
    if not expected or not expected.replace('-', '').isalnum():
        raise ProjectTargetError('Pass --project-ref with the new Supabase project reference.')

    auth_ref = _project_ref_from_supabase_url(os.environ.get('SUPABASE_URL', ''))
    if auth_ref != expected:
        raise ProjectTargetError('SUPABASE_URL does not match --project-ref; no database connection was opened.')

    migration_url = os.environ.get('MIGRATION_DATABASE_URL', '').strip()
    if not migration_url:
        raise ProjectTargetError('MIGRATION_DATABASE_URL is required locally; no database connection was opened.')
    if _project_ref_from_database_url(migration_url) != expected:
        raise ProjectTargetError('MIGRATION_DATABASE_URL does not match --project-ref; no database connection was opened.')

    runtime_url = os.environ.get('DATABASE_URL', '').strip()
    if require_runtime_url and not runtime_url:
        raise ProjectTargetError('DATABASE_URL for fuel_runtime is required; no database connection was opened.')
    if runtime_url and _project_ref_from_database_url(runtime_url) != expected:
        raise ProjectTargetError('DATABASE_URL does not match --project-ref; no database connection was opened.')

    return expected
