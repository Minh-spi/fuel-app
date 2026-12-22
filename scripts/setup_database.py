"""Explicit one-time setup: schema, runtime permissions, then readiness check."""
import sys
import argparse
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import psycopg
from scripts.migrate import apply_migrations
from scripts.create_runtime_role import provision
from scripts.check_database import main as check
from backend.db import ConfigurationError
from backend.diagnostics import database_problem
from scripts.project_target import validate_project_target

def main(project_ref=None):
    try:
        if not project_ref:
            raise ValueError('Pass --project-ref with the new Supabase project reference. Setup stopped before connecting.')
        validate_project_target(project_ref, require_runtime_url=True)
        apply_migrations(project_ref=project_ref)
        print('Schema ready.')
        provision(project_ref=project_ref)
        print('Runtime permissions ready. Existing data and passwords preserved.')
    except (ConfigurationError, psycopg.Error) as error:
        code, message=database_problem(error)
        print(code+': '+message,file=sys.stderr)
        return 1
    except ValueError as error:
        print(str(error),file=sys.stderr)
        return 1
    return check()

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Initialize or verify Fuel App schema, runtime role and grants.')
    parser.add_argument('--project-ref', required=True, help='Supabase project reference checked against all configured URLs before connecting.')
    arguments = parser.parse_args()
    sys.exit(main(arguments.project_ref))
