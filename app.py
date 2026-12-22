"""Vercel Flask entrypoint. No database or network activity at import time."""
import json
import os
import hmac
from uuid import uuid4
from decimal import InvalidOperation
from urllib.parse import urlsplit
from flask import Flask, request, Response, send_from_directory, g
from werkzeug.exceptions import HTTPException
import psycopg
from backend.config import ROOT
from backend.db import connect, ConfigurationError
from backend.serialization import serialize
from backend import services
from backend import auth
from backend import authorization as access
from backend.diagnostics import database_problem, check_database

app = Flask(__name__, static_folder=None)
app.config['MAX_CONTENT_LENGTH'] = 20000

def respond(data, status=200):
    return Response(json.dumps(serialize(data), ensure_ascii=False), status=status,
        content_type='application/json; charset=utf-8', headers={'Cache-Control': 'no-store'})

@app.before_request
def validate_origin():
    if not request.path.startswith('/api/'):
        return None
    if request.method == 'POST':
        origin = request.headers.get('Origin')
        allowed = os.environ.get('APP_ORIGIN', '').rstrip('/')
        if origin:
            parsed = urlsplit(origin)
            # Vercel/preview host may differ from the configured production origin.
            same_host = parsed.scheme in ('http', 'https') and parsed.netloc == request.host and not parsed.path
            if origin.rstrip('/') != allowed and not same_host:
                return respond({'error': 'Origin không hợp lệ.'}, 403)
    public_paths=('/api/health','/api/config','/api/auth/register','/api/auth/login','/api/auth/recovery',
        '/api/auth/verify-otp','/api/auth/resend-otp','/api/auth/refresh')
    if request.path.startswith('/api/') and request.path not in public_paths and request.path != '/api/prices/cron':
        if app.testing:
            g.owner_id=None
        else:
            header=request.headers.get('Authorization','')
            token=header[7:].strip() if header.lower().startswith('bearer ') else ''
            user=auth.current_user(token)
            if user is None:
                return respond({'error':'Phiên đăng nhập đã hết hạn. Hãy đăng nhập lại.','code':'auth_required'},401)
            g.owner_id=user['id']
            g.access_token=token
            g.user_email=user.get('email','')
            g.email_verified=user.get('email_verified',False)
            if not g.email_verified:
                return respond({'error':'Hãy xác minh email trước khi dùng tài khoản.','code':'email_unverified'},403)
            try:
                with connect(readonly=True) as db:
                    g.profile,g.roles=access.get_access(db,g.owner_id)
            except access.AuthorizationError as error:
                if error.code!='profile_required': raise
                provision_verified_user(user)
                with connect(readonly=True) as db:
                    g.profile,g.roles=access.get_access(db,g.owner_id)
            if g.profile['email_verified_at'] is None:
                with connect() as db:
                    db.execute('UPDATE profiles SET email=%s,email_verified_at=now(),updated_at=now() WHERE user_id=%s AND email_verified_at IS NULL',(g.user_email.lower(),g.owner_id))

def read_data():
    # Keep compatibility with the original server, including JSON bodies without a content-type.
    try:
        data = json.loads(request.get_data())
    except (ValueError, UnicodeError):
        raise ValueError('Dữ liệu JSON không hợp lệ.')
    if not isinstance(data, dict):
        raise ValueError('Dữ liệu không hợp lệ.')
    return data

@app.get('/api/state')
def state():
    if g.owner_id is not None:
        with connect() as db:
            services.claim_legacy_data(db,g.owner_id,getattr(g,'user_email',''),getattr(g,'email_verified',False))
    with connect(readonly=True) as db:
        return respond(services.snapshot(db, g.owner_id))

@app.get('/api/config')
def public_app_config():
    try:
        url,key=auth.public_config()
    except auth.AuthConfigurationError:
        app.logger.error('Auth configuration unavailable (request %s).',uuid4())
        return respond({'error':'Hệ thống đang gặp sự cố. Vui lòng thử lại sau.','code':'system_error'},503)
    ttl,resend,otp_ready=otp_settings()
    return respond({'auth_enabled':True,'otp_enabled':otp_ready,'otp_ttl_seconds':ttl,'otp_resend_seconds':resend,
        'app_origin':os.environ.get('APP_ORIGIN','').rstrip('/')})


def otp_settings():
    try:
        ttl=int(os.environ.get('AUTH_OTP_TTL_SECONDS',''))
        resend=int(os.environ.get('AUTH_OTP_RESEND_SECONDS','60'))
    except (TypeError,ValueError):
        return None,60,False
    # Confirm signup content and the UI countdown both say exactly five minutes.
    return ttl,resend,ttl==300 and resend==60

def client_identity():
    forwarded=request.headers.get('X-Forwarded-For','').split(',')[0].strip()
    return forwarded or request.remote_addr or 'unknown'

@app.post('/api/auth/register')
def register():
    if not otp_settings()[2]:
        raise auth.AuthConfigurationError('OTP expiry must match the Supabase Auth configuration.')
    data=read_data()
    username=access.normalize_username(data.get('username'))
    full_name=str(data.get('full_name') or '').strip()
    email=str(data.get('email') or '').strip().lower()
    password=data.get('password')
    if not 1<=len(full_name)<=120 or len(email)>320 or '@' not in email: raise ValueError('Kiểm tra họ tên và email.')
    if not isinstance(password,str) or not 8<=len(password)<=256: raise ValueError('Mật khẩu cần có 8-256 ký tự.')
    if password!=data.get('password_confirmation'): raise ValueError('Mật khẩu xác nhận không khớp.')
    if data.get('terms_accepted') is not True: raise ValueError('Bạn cần đồng ý điều khoản và chính sách quyền riêng tư.')
    terms=os.environ.get('TERMS_VERSION','v1');privacy=os.environ.get('PRIVACY_VERSION','v1')
    with connect() as db:
        access.rate_limit(db,'register_ip',client_identity(),5,3600)
        if db.execute('SELECT 1 FROM reserved_usernames WHERE username=%s',(username,)).fetchone(): raise ValueError('Username này không được sử dụng.')
        if db.execute('SELECT 1 FROM profiles WHERE lower(username)=lower(%s)',(username,)).fetchone(): raise ValueError('Username này đã được sử dụng.')
    result=auth.call('signup',method='POST',payload={'email':email,'password':password,'data':{
        'username':username,'full_name':full_name,'terms_accepted':True,
        'terms_version':terms,'privacy_version':privacy}})
    user=result.get('user') or result
    if not user.get('id'):
        raise auth.AuthError('Không thể bắt đầu xác thực email. Vui lòng thử lại.',502)
    return respond({'ok':True,'otp_required':True,'email':email},202)


def provision_verified_user(user):
    """Idempotently repair a verified Auth user without changing identity or ownership."""
    user_id=user.get('id')
    email=str(user.get('email') or '').strip().lower()
    if not user_id or not email:
        raise auth.AuthError('Không thể hoàn tất tài khoản đã xác thực.',502)
    metadata=user.get('user_metadata') or {}
    if not isinstance(metadata,dict): metadata={}
    try:
        username=access.normalize_username(metadata.get('username')) if metadata.get('username') else None
    except ValueError:
        username=None
    full_name=str(metadata.get('full_name') or '').strip()[:120] or None
    accepted=metadata.get('terms_accepted') is True
    terms_version=str(metadata.get('terms_version') or os.environ.get('TERMS_VERSION','v1')) if accepted else None
    privacy_version=str(metadata.get('privacy_version') or os.environ.get('PRIVACY_VERSION','v1')) if accepted else None
    try:
        with connect() as db:
            profile=db.execute('SELECT username FROM profiles WHERE user_id=%s',(user_id,)).fetchone()
            username_to_add=username if profile is None or not profile.get('username') else None
            if username_to_add:
                if db.execute('SELECT 1 FROM reserved_usernames WHERE username=%s',(username_to_add,)).fetchone():
                    raise auth.AuthError('Tên người dùng này không được sử dụng.',409)
                conflict=db.execute('SELECT 1 FROM profiles WHERE lower(username)=lower(%s) AND user_id<>%s',(username_to_add,user_id)).fetchone()
                if conflict:
                    raise auth.AuthError('Tên người dùng này đã được sử dụng. Hãy đăng ký với tên khác.',409)
            db.execute("""INSERT INTO profiles(user_id,email,username,full_name,terms_accepted_at,terms_version,privacy_version,email_verified_at)
                VALUES(%s,%s,%s,%s,CASE WHEN %s THEN now() ELSE NULL END,%s,%s,now())
                ON CONFLICT(user_id) DO UPDATE SET email=excluded.email,
                    email_verified_at=COALESCE(profiles.email_verified_at,excluded.email_verified_at),
                    username=COALESCE(profiles.username,excluded.username),
                    full_name=COALESCE(NULLIF(profiles.full_name,''),excluded.full_name),
                    terms_accepted_at=COALESCE(profiles.terms_accepted_at,excluded.terms_accepted_at),
                    terms_version=COALESCE(profiles.terms_version,excluded.terms_version),
                    privacy_version=COALESCE(profiles.privacy_version,excluded.privacy_version),updated_at=now()""",
                (user_id,email,username,full_name,accepted,terms_version,privacy_version))
            # A missing role on a legacy account is repaired as an ordinary user only.
            db.execute("INSERT INTO user_roles(user_id,role) VALUES(%s,'user') ON CONFLICT DO NOTHING",(user_id,))
    except psycopg.errors.UniqueViolation:
        raise auth.AuthError('Tên người dùng này đã được sử dụng. Hãy đăng ký với tên khác.',409) from None


@app.post('/api/auth/verify-otp')
def verify_signup_otp():
    data=read_data();email=str(data.get('email') or '').strip().lower();token=str(data.get('token') or '').strip()
    if not email or len(email)>320 or not token.isdigit() or len(token)!=6:
        raise ValueError('Nhập mã xác thực gồm 6 chữ số.')
    with connect() as db: access.rate_limit(db,'otp_verify',client_identity()+'|'+email,10,900)
    result=auth.call('verify',method='POST',payload={'type':'signup','email':email,'token':token})
    user=result.get('user') or {}
    if not (result.get('access_token') and user.get('id') and (user.get('email_confirmed_at') or user.get('confirmed_at'))):
        raise auth.AuthError('Mã xác thực không đúng hoặc đã hết hạn.',400)
    provision_verified_user(user)
    return respond(result)


@app.post('/api/auth/resend-otp')
def resend_signup_otp():
    data=read_data();email=str(data.get('email') or '').strip().lower()
    if not email or len(email)>320: raise ValueError('Email không hợp lệ.')
    _,resend_seconds,ready=otp_settings()
    if not ready: raise auth.AuthConfigurationError('OTP expiry must match the Supabase Auth configuration.')
    with connect() as db: access.rate_limit(db,'otp_resend',client_identity()+'|'+email,1,resend_seconds)
    auth.call('resend',method='POST',payload={'type':'signup','email':email})
    return respond({'ok':True,'message':'Nếu có tài khoản đăng ký đang chờ xác thực, mã mới sẽ được gửi.'})

@app.post('/api/auth/login')
def login():
    data=read_data();identifier=str(data.get('identifier') or '').strip();password=data.get('password')
    if not identifier or not isinstance(password,str): raise ValueError('Nhập email/username và mật khẩu.')
    with connect() as db:
        access.rate_limit(db,'login_ip',client_identity(),10,900)
        email=identifier.lower()
        if '@' not in email:
            try: username=access.normalize_username(identifier)
            except ValueError: username='invalid-user'
            row=db.execute('SELECT email FROM profiles WHERE lower(username)=lower(%s)',(username,)).fetchone()
            email=row['email'] if row else 'invalid-'+username+'@invalid.local'
    try:
        result=auth.call('token?grant_type=password',method='POST',payload={'email':email,'password':password})
    except auth.AuthError:
        raise auth.AuthError('Email/username hoặc mật khẩu chưa đúng.',401) from None
    user=result.get('user') or {}
    if not (user.get('email_confirmed_at') or user.get('confirmed_at')):
        raise auth.AuthError('Email chưa được xác thực. Hãy xác thực email trước khi đăng nhập.',403)
    provision_verified_user(user)
    return respond(result)


@app.post('/api/auth/refresh')
def refresh_auth_session():
    data=read_data();refresh_token=str(data.get('refresh_token') or '').strip()
    if not refresh_token: raise ValueError('Phiên đăng nhập không hợp lệ. Hãy đăng nhập lại.')
    return respond(auth.call('token?grant_type=refresh_token',method='POST',payload={'refresh_token':refresh_token}))

@app.post('/api/auth/recovery')
def recovery_request():
    data=read_data();email=str(data.get('email') or '').strip().lower()
    if not email or len(email)>320: raise ValueError('Email không hợp lệ.')
    with connect() as db: access.rate_limit(db,'recovery_ip',client_identity(),5,3600)
    origin=os.environ.get('APP_ORIGIN','').rstrip('/')
    auth.call('recover?'+__import__('urllib.parse').parse.urlencode({'redirect_to':origin+'/?auth=recovery'}),method='POST',payload={'email':email})
    return respond({'ok':True,'message':'Nếu tài khoản tồn tại, email khôi phục sẽ được gửi.'})


@app.put('/api/auth/password')
def update_password():
    data=read_data();password=data.get('password')
    if not isinstance(password,str) or not 8<=len(password)<=256: raise ValueError('Mật khẩu cần có 8-256 ký tự.')
    return respond({'ok':True,'user':auth.call('user',method='PUT',payload={'password':password},token=g.access_token)})


@app.post('/api/auth/logout')
def logout():
    auth.call('logout',method='POST',token=g.access_token)
    return respond({'ok':True})

@app.get('/api/me')
def me():
    return respond({'profile':access.public_profile(g.profile,g.roles),'email':g.user_email,'email_verified':g.email_verified})

@app.patch('/api/me/profile')
def update_profile():
    data=read_data();name=str(data.get('full_name') or '').strip();username=access.normalize_username(data.get('username'))
    if not 1<=len(name)<=120: raise ValueError('Họ tên cần từ 1 đến 120 ký tự.')
    with connect() as db:
        if db.execute('SELECT 1 FROM reserved_usernames WHERE username=%s',(username,)).fetchone(): raise ValueError('Username này không được sử dụng.')
        db.execute('UPDATE profiles SET username=%s,full_name=%s,updated_at=now() WHERE user_id=%s',(username,name,g.owner_id))
    with connect(readonly=True) as db: profile,roles=access.get_access(db,g.owner_id)
    return respond({'profile':access.public_profile(profile,roles)})

def admin_gate(db):
    access.require_admin(db,g.owner_id)

@app.get('/api/admin/overview')
def admin_overview():
    with connect(readonly=True) as db:
        admin_gate(db)
        counts=db.execute("""SELECT count(*) AS users,count(*) FILTER(WHERE status='active') AS active_users,
            count(*) FILTER(WHERE status='locked') AS locked_users FROM profiles""").fetchone()
        return respond({'counts':counts})

@app.get('/api/admin/users')
def admin_users():
    query=str(request.args.get('q','')).strip()[:100];limit=min(max(int(request.args.get('limit',50)),1),100);offset=max(int(request.args.get('offset',0)),0)
    with connect() as db:
        admin_gate(db)
        rows=list(db.execute("""SELECT user_id,email,email_verified_at,username,full_name,status,created_at FROM profiles
            WHERE (%s='' OR email ILIKE %s OR username ILIKE %s OR full_name ILIKE %s)
            ORDER BY created_at DESC LIMIT %s OFFSET %s""",(query,'%'+query+'%','%'+query+'%','%'+query+'%',limit,offset)))
        for row in rows:
            row['roles']=[r['role'] for r in db.execute('SELECT role FROM user_roles WHERE user_id=%s',(row['user_id'],) )]
        return respond({'users':rows,'limit':limit,'offset':offset})

@app.get('/api/admin/users/<user_id>')
def admin_user(user_id):
    with connect() as db:
        admin_gate(db)
        row=db.execute('SELECT user_id,email,email_verified_at,username,full_name,status,created_at,updated_at FROM profiles WHERE user_id=%s',(user_id,)).fetchone()
        if row is None: return respond({'error':'Không tìm thấy tài khoản.'},404)
        access.audit(db,g.owner_id,'user.profile_view','user',user_id,{'section':'profile'})
        row['roles']=[r['role'] for r in db.execute('SELECT role FROM user_roles WHERE user_id=%s',(user_id,))]
        return respond(row)

@app.get('/api/admin/users/<user_id>/vehicles')
def admin_user_vehicles(user_id):
    with connect() as db:
        admin_gate(db)
        rows=list(db.execute('SELECT id,name,vehicle_type,brand,model,model_year,license_plate,city,price_zone,is_active,created_at FROM vehicles WHERE owner_id=%s ORDER BY id',(user_id,)))
        access.audit(db,g.owner_id,'user.vehicles_view','user',user_id,{'count':len(rows)})
        return respond({'vehicles':rows})

@app.get('/api/admin/users/<user_id>/refueling-logs')
def admin_user_logs(user_id):
    limit=min(max(int(request.args.get('limit',100)),1),200);offset=max(int(request.args.get('offset',0)),0)
    with connect() as db:
        admin_gate(db)
        rows=list(db.execute('SELECT r.* FROM refueling_logs r JOIN vehicles v ON v.id=r.vehicle_id WHERE v.owner_id=%s ORDER BY r.refueled_on DESC,r.refueled_time DESC NULLS LAST,r.id DESC LIMIT %s OFFSET %s',(user_id,limit,offset)))
        access.audit(db,g.owner_id,'user.refueling_logs_view','user',user_id,{'count':len(rows),'offset':offset})
        return respond({'logs':rows,'limit':limit,'offset':offset})

@app.post('/api/admin/users/<user_id>/lock')
def admin_lock_user(user_id):
    with connect() as db:
        admin_gate(db)
        target=db.execute('SELECT status FROM profiles WHERE user_id=%s FOR UPDATE',(user_id,)).fetchone()
        if target is None: return respond({'error':'Không tìm thấy tài khoản.'},404)
        if db.execute("SELECT 1 FROM user_roles WHERE user_id=%s AND role='admin'",(user_id,)).fetchone():
            admins=db.execute("SELECT count(*) AS n FROM user_roles r JOIN profiles p ON p.user_id=r.user_id WHERE r.role='admin' AND p.status='active'").fetchone()['n']
            if admins<=1: raise ValueError('Không thể khóa Admin cuối cùng.')
        db.execute("UPDATE profiles SET status='locked',updated_at=now() WHERE user_id=%s",(user_id,))
        access.audit(db,g.owner_id,'user.lock','user',user_id)
    auth.service_call('users/'+user_id+'/logout',method='POST')
    return respond({'ok':True})

@app.post('/api/admin/users/<user_id>/unlock')
def admin_unlock_user(user_id):
    with connect() as db:
        admin_gate(db)
        db.execute("UPDATE profiles SET status='active',updated_at=now() WHERE user_id=%s",(user_id,))
        access.audit(db,g.owner_id,'user.unlock','user',user_id)
    return respond({'ok':True})

@app.post('/api/admin/users/<user_id>/password-reset')
def admin_password_reset(user_id):
    with connect() as db:
        admin_gate(db)
        row=db.execute('SELECT email FROM profiles WHERE user_id=%s',(user_id,)).fetchone()
        if row is None: return respond({'error':'Không tìm thấy tài khoản.'},404)
        access.audit(db,g.owner_id,'user.password_reset_requested','user',user_id)
    auth.call('recover?'+__import__('urllib.parse').parse.urlencode({'redirect_to':os.environ.get('APP_ORIGIN','').rstrip('/')+'/?auth=recovery'}),method='POST',payload={'email':row['email']})
    return respond({'ok':True})

@app.get('/api/admin/audit-logs')
def admin_audit_logs():
    limit=min(max(int(request.args.get('limit',100)),1),200);offset=max(int(request.args.get('offset',0)),0)
    with connect(readonly=True) as db:
        admin_gate(db)
        rows=list(db.execute('SELECT id,actor_user_id,action,target_type,target_id,occurred_at,request_id,metadata FROM audit_logs ORDER BY occurred_at DESC LIMIT %s OFFSET %s',(limit,offset)))
        return respond({'audit_logs':rows,'limit':limit,'offset':offset})

@app.get('/api/health')
def health():
    result=check_database()
    return respond(result,200 if result.get('ok') else 503)

@app.get('/api/quote')
def quote():
    with connect(readonly=True) as db:
        return respond(services.quote(db, request.args['vehicle_id'], request.args['refueled_on'], request.args.get('refueled_time'), request.args.get('fuel_type_id'), g.owner_id))

def mutate(action):
    data = read_data()
    with connect() as db:
        action(db, data)
    with connect(readonly=True) as db:
        return respond(services.snapshot(db, g.owner_id))

@app.post('/api/vehicles')
def vehicles():
    return mutate(lambda db,data:services.save_vehicle(db,data,g.owner_id))

@app.post('/api/logs')
def logs():
    return mutate(lambda db, data: services.save_log(db, data, data.get('id') or None, owner_id=g.owner_id))

@app.post('/api/logs/delete')
def delete_log():
    return mutate(lambda db, data: services.delete_log(db, data['id'],g.owner_id))

@app.post('/api/prices')
def prices():
    return mutate(lambda db, data: services.put_price(db, {**data, 'source_url':'manual', 'source_updated_at':None},g.owner_id))

@app.post('/api/prices/sync')
def sync():
    read_data()
    services.sync_prices('manual')
    with connect(readonly=True) as db:
        return respond(services.snapshot(db,g.owner_id))

@app.get('/api/prices/cron')
def scheduled_price_sync():
    expected=os.environ.get('CRON_SECRET','')
    supplied=request.headers.get('Authorization','')
    if not expected or not hmac.compare_digest(supplied,'Bearer '+expected):
        return respond({'error':'Không được phép.'},401)
    result=services.sync_prices_daily()
    return respond({'ok':True,**result})

@app.post('/api/sample')
def sample():
    return mutate(lambda db, data: services.add_sample(db,g.owner_id))

@app.errorhandler(auth.AuthConfigurationError)
def auth_configuration_error(error):
    request_id=str(uuid4());app.logger.error('Auth configuration failure (request %s).',request_id)
    return respond({'error':'Hệ thống đang gặp sự cố. Vui lòng thử lại sau.','code':'system_error','request_id':request_id},503)

@app.errorhandler(auth.AuthError)
def auth_error(error):
    request_id=str(uuid4())
    if error.status>=500:
        app.logger.error('Supabase Auth operation failed (status=%s, request=%s).',error.status,request_id)
    return respond({'error':str(error),'request_id':request_id},error.status)

@app.get('/')
def home():
    return send_from_directory(ROOT / 'public', 'index.html')

@app.get('/<path:filename>')
def local_static(filename):
    # Vercel serves existing public/** assets via CDN; this also supports python server.py.
    if filename.startswith('api/'):
        return respond({'error':'Không tìm thấy API.'}, 404)
    return send_from_directory(ROOT / 'public', filename)

def validation_error(error):
    return respond({'error': str(error)}, 400)

for exception in (ValueError, KeyError, TypeError, OverflowError, InvalidOperation):
    app.register_error_handler(exception, validation_error)

@app.errorhandler(ConfigurationError)
def configuration_error(error):
    request_id=str(uuid4());app.logger.error('Database configuration failure (request %s).',request_id)
    return respond({'error':'Hệ thống đang gặp sự cố. Vui lòng thử lại sau.','code':'system_error','request_id':request_id},503)

@app.errorhandler(psycopg.Error)
def database_error(error):
    # Never include a DSN, SQL parameters, or PostgreSQL error details in responses/logs.
    code, message = database_problem(error)
    request_id=str(uuid4());app.logger.error('Database request failed (code=%s, sqlstate=%s, request=%s).',code,error.sqlstate,request_id)
    return respond({'error':'Hệ thống đang gặp sự cố. Vui lòng thử lại sau.','code':code,'request_id':request_id}, 500 if code == 'database_operation' else 503)

@app.errorhandler(HTTPException)
def http_error(error):
    messages = {400:'Dữ liệu không hợp lệ.', 404:'Không tìm thấy API.', 405:'Phương thức không hợp lệ.', 413:'Dữ liệu quá lớn.'}
    return respond({'error':messages.get(error.code, 'Không thể xử lý yêu cầu.')}, error.code)
