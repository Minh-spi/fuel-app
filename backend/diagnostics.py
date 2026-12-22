"""Safe operational errors: never include database messages, DSNs, or credentials."""
import psycopg
from backend.db import connect, ConfigurationError
from backend.config import ROOT

def database_problem(error):
    if isinstance(error, ConfigurationError):
        return 'database_configuration', str(error)
    if isinstance(error, (psycopg.errors.UndefinedTable, psycopg.errors.InvalidSchemaName, psycopg.errors.UndefinedColumn)):
        return 'database_schema', 'Database chưa có schema đúng phiên bản. Chạy scripts/migrate.py với MIGRATION_DATABASE_URL, chạy đầy đủ các migration theo thứ tự, rồi kiểm tra lại.'
    if isinstance(error, psycopg.errors.InsufficientPrivilege):
        return 'database_permissions', 'Tài khoản database chưa đủ quyền. Chạy scripts/create_runtime_role.py để cấp lại quyền cho fuel_runtime, rồi kiểm tra DATABASE_URL dùng đúng tài khoản.'
    if isinstance(error, (psycopg.errors.InvalidPassword, psycopg.errors.InvalidAuthorizationSpecification)):
        return 'database_authentication', 'Đăng nhập PostgreSQL thất bại. Kiểm tra user, mật khẩu database và project trong connection string; cập nhật biến trên Vercel rồi Redeploy.'
    if isinstance(error, psycopg.OperationalError):
        return 'database_connection', 'Không kết nối được PostgreSQL. Kiểm tra project Supabase đang hoạt động, user/mật khẩu, host Transaction pooler cổng 6543 và SSL. Cập nhật Environment Variables đúng môi trường rồi Redeploy.'
    return 'database_operation', 'Thao tác database thất bại. Dữ liệu của transaction lỗi không được lưu. Kiểm tra cấu hình/schema bằng scripts/check_database.py.'

def check_database():
    with connect(readonly=True) as db:
        database_identity=db.execute('SELECT current_database() AS database,current_user AS role').fetchone()
        required={
            'vehicles':{'id','owner_id','name','license_plate','default_fuel_type_id','price_zone','city','tank_capacity_liters','created_at','vehicle_type','transmission_type','brand','model','model_year','engine_displacement_cc','purchased_on','notes','is_active','updated_at'},
            'refueling_logs':{'id','vehicle_id','refueled_on','refueled_time','odometer_tenths','total_cost_vnd','unit_price_vnd_per_liter','volume_liters','notes','fuel_price_id','fuel_type_id','price_zone','odo_source','created_at','updated_at'},
            'fuel_prices':{'id','owner_id','fuel_type_id','price_zone','effective_at','unit_price_vnd_per_liter','source_url','source_updated_at','created_at','updated_at'},
            'fuel_types':{'id','code','name','category','is_active','created_at','updated_at'},
            'app_metadata':{'key','value'},'app_locks':{'name','token','expires_at'},
            'price_sync_runs':{'id','run_date','trigger','status','started_at','finished_at','observed_rows','inserted_rows','changed_rows','unchanged_rows','error_message'},
            'profiles':{'user_id','email','email_verified_at','username','full_name','status','terms_accepted_at','terms_version','privacy_version','created_at','updated_at'},
            'user_roles':{'user_id','role','granted_by','created_at'},
            'audit_logs':{'id','actor_user_id','action','target_type','target_id','occurred_at','request_id','metadata'},
            'reserved_usernames':{'username','reason','created_at'},
            'auth_rate_limits':{'bucket_hash','window_started_at','request_count','expires_at'},
            'schema_migrations':{'version','applied_at'},
        }
        present={r['table_name'] for r in db.execute("SELECT c.relname AS table_name FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='fuel_app' AND c.relkind IN ('r','p')")}
        actual_columns={}
        for row in db.execute("SELECT c.relname AS table_name,a.attname AS column_name FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace JOIN pg_catalog.pg_attribute a ON a.attrelid=c.oid WHERE n.nspname='fuel_app' AND c.relkind IN ('r','p') AND a.attnum>0 AND NOT a.attisdropped"):
            actual_columns.setdefault(row['table_name'],set()).add(row['column_name'])
        missing_tables=sorted(set(required)-present)
        required_fuel_type_codes={'E10_RON95_III','E10_RON95_V','E5_RON92_II','RON95_III'}
        if 'fuel_types' in present:
            present_fuel_type_codes={r['code'] for r in db.execute('SELECT code FROM fuel_app.fuel_types')}
            missing_fuel_types=sorted(required_fuel_type_codes-present_fuel_type_codes)
        else:
            missing_fuel_types=sorted(required_fuel_type_codes)
        missing_columns={table:sorted(columns-actual_columns.get(table,set())) for table,columns in required.items() if table in present and columns-actual_columns.get(table,set())}
        has_migrations=bool(db.execute("SELECT to_regclass('fuel_app.schema_migrations') IS NOT NULL AS present").fetchone()['present'])
        migration_ledger_readable=has_migrations and db.execute("SELECT has_table_privilege(current_user,'fuel_app.schema_migrations','SELECT') AS allowed").fetchone()['allowed']
        applied={r['version'] for r in db.execute('SELECT version FROM fuel_app.schema_migrations')} if migration_ledger_readable else set()
        expected={p.stem for p in (ROOT/'migrations').glob('[0-9]*.sql')}
        missing_migrations=sorted(expected-applied) if migration_ledger_readable else None
        unknown_migrations=sorted(applied-expected)
        required_privileges={
            'vehicles':('SELECT','INSERT','UPDATE','DELETE'),'refueling_logs':('SELECT','INSERT','UPDATE','DELETE'),
            'fuel_prices':('SELECT','INSERT','UPDATE','DELETE'),'app_metadata':('SELECT','INSERT','UPDATE','DELETE'),
            'app_locks':('SELECT','INSERT','UPDATE','DELETE'),'fuel_types':('SELECT',),
            'price_sync_runs':('SELECT','INSERT','UPDATE','DELETE'),'profiles':('SELECT','INSERT','UPDATE'),
            'user_roles':('SELECT','INSERT'),'audit_logs':('SELECT','INSERT'),'reserved_usernames':('SELECT','INSERT'),
            'auth_rate_limits':('SELECT','INSERT','UPDATE','DELETE')}
        missing_privileges=[]
        if database_identity['role']!='fuel_runtime':
            missing_privileges.append('DATABASE_URL must connect as fuel_runtime')
        for table,privileges in required_privileges.items():
            if table not in present: continue
            for privilege in privileges:
                ok=db.execute('SELECT has_table_privilege(current_user,%s,%s) AS allowed',('fuel_app.'+table,privilege)).fetchone()['allowed']
                if not ok: missing_privileges.append('fuel_app.'+table+':'+privilege)
        expected_indexes={
            'fuel_history','price_history_v2','fuel_log_price','vehicle_fuel_type','refueling_fuel_type',
            'vehicles_owner','fuel_price_manual_unique','fuel_price_legacy_manual_unique','fuel_price_shared_unique',
            'fuel_price_owner','price_sync_once_per_day','price_sync_recent','profile_username_unique',
            'profiles_status_created','profiles_email_lower','user_roles_role','audit_logs_recent',
            'audit_logs_actor_recent','audit_logs_target_recent','auth_rate_limits_expiry'}
        actual_indexes={r['indexname'] for r in db.execute("SELECT indexname FROM pg_catalog.pg_indexes WHERE schemaname='fuel_app'")}
        missing_indexes=sorted(expected_indexes-actual_indexes)
        primary_key_tables={r['table_name'] for r in db.execute("""
            SELECT c.relname AS table_name FROM pg_catalog.pg_constraint k
            JOIN pg_catalog.pg_class c ON c.oid=k.conrelid
            JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname='fuel_app' AND k.contype='p'
        """)}
        missing_primary_keys=sorted(set(required)-primary_key_tables)
        fk_counts={r['table_name']:r['count'] for r in db.execute("""
            SELECT c.relname AS table_name,count(*) AS count FROM pg_catalog.pg_constraint k
            JOIN pg_catalog.pg_class c ON c.oid=k.conrelid
            JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname='fuel_app' AND k.contype='f' GROUP BY c.relname
        """)}
        # owner_id is intentionally enforced by Flask ownership checks, not an FK.
        expected_foreign_keys={'vehicles':1,'fuel_prices':1,'refueling_logs':3,'profiles':1,'user_roles':2,'audit_logs':1}
        missing_foreign_keys={table:{'expected_at_least':count,'actual':fk_counts.get(table,0)}
            for table,count in expected_foreign_keys.items() if fk_counts.get(table,0)<count}
        check_counts={r['table_name']:r['count'] for r in db.execute("""
            SELECT c.relname AS table_name,count(*) AS count FROM pg_catalog.pg_constraint k
            JOIN pg_catalog.pg_class c ON c.oid=k.conrelid
            JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname='fuel_app' AND k.contype='c' GROUP BY c.relname
        """)}
        expected_checks={'vehicles':5,'fuel_prices':4,'refueling_logs':7,'fuel_types':4,
            'price_sync_runs':3,'profiles':3,'user_roles':1,'reserved_usernames':1,
            'audit_logs':3,'auth_rate_limits':2}
        missing_check_constraints={table:{'expected_at_least':count,'actual':check_counts.get(table,0)}
            for table,count in expected_checks.items() if check_counts.get(table,0)<count}
        sequences=('vehicles_id_seq','refueling_logs_id_seq','fuel_prices_id_seq','fuel_types_id_seq','price_sync_runs_id_seq','audit_logs_id_seq')
        actual_sequences={r['sequence_name'] for r in db.execute("""
            SELECT c.relname AS sequence_name FROM pg_catalog.pg_class c
            JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
            WHERE n.nspname='fuel_app' AND c.relkind='S'
        """)}
        missing_sequences=sorted(set(sequences)-actual_sequences)
        for sequence in ('vehicles_id_seq','refueling_logs_id_seq','fuel_prices_id_seq','price_sync_runs_id_seq','audit_logs_id_seq'):
            table=sequence.removesuffix('_id_seq')
            if sequence in actual_sequences and table in present and not db.execute("SELECT has_sequence_privilege(current_user,%s,'USAGE') AS allowed",('fuel_app.'+sequence,)).fetchone()['allowed']:
                missing_privileges.append('fuel_app.'+sequence+':USAGE')
        if not db.execute("SELECT has_schema_privilege(current_user,'fuel_app','USAGE') AS allowed").fetchone()['allowed']:
            missing_privileges.append('fuel_app:USAGE')
    if has_migrations and not migration_ledger_readable: missing_privileges.append('fuel_app.schema_migrations:SELECT')
    ok=migration_ledger_readable and not any((missing_tables,missing_columns,missing_migrations,unknown_migrations,
        missing_privileges,missing_indexes,missing_primary_keys,missing_foreign_keys,missing_check_constraints,
        missing_sequences,missing_fuel_types))
    return {'ok':ok,'database':'ready' if ok else 'not_ready','database_identity':database_identity,
        'current_migration':max(applied) if applied else None,
        'migration_ledger_readable':migration_ledger_readable,
        'expected_migrations':sorted(expected),'missing_migrations':missing_migrations,'unknown_migrations':unknown_migrations,
        'missing_tables':missing_tables,'missing_columns':missing_columns,'missing_indexes':missing_indexes,
        'missing_primary_keys':missing_primary_keys,'missing_foreign_keys':missing_foreign_keys,
        'missing_check_constraints':missing_check_constraints,'missing_sequences':missing_sequences,
        'missing_fuel_types':missing_fuel_types,'missing_privileges':missing_privileges}
