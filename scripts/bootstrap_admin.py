"""Explicit, idempotent admin bootstrap. Never run without the owner's UUID approval."""
import argparse
import os
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.db import connect,ConfigurationError
from backend.authorization import audit
import psycopg

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--user-id',required=True,help='UUID explicitly confirmed by the project owner')
    args=parser.parse_args()
    approved=os.environ.get('CONFIRM_ADMIN_USER_ID','').strip()
    if not approved or approved.lower()!=args.user_id.lower():
        print('Refusing: set CONFIRM_ADMIN_USER_ID to the owner-confirmed UUID before provisioning.',file=sys.stderr)
        return 2
    with connect(migration=True) as db:
        row=db.execute("SELECT user_id FROM profiles WHERE user_id=%s AND status='active' FOR UPDATE",(args.user_id,)).fetchone()
        if row is None: raise ValueError('Active profile not found; no role was granted.')
        db.execute("INSERT INTO user_roles(user_id,role) VALUES(%s,'admin') ON CONFLICT DO NOTHING",(args.user_id,))
        audit(db,args.user_id,'admin.bootstrap','user',args.user_id,{'source':'explicit_local_bootstrap'})
    print('Admin role provisioned for the confirmed UUID.')
    return 0

if __name__=='__main__':
    try: sys.exit(main())
    except (ValueError,ConfigurationError,psycopg.Error) as error:
        print('Admin bootstrap failed ('+type(error).__name__+'). No credentials or SQL details printed.',file=sys.stderr)
        sys.exit(1)
