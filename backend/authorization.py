"""Database-backed profiles, roles, request throttling and admin audit helpers."""
import hashlib
import re
from uuid import uuid4
import json

USERNAME_RE = re.compile(r'^[a-z0-9._]{4,30}$')

class AuthorizationError(ValueError):
    def __init__(self, message, status=403, code='forbidden'):
        super().__init__(message)
        self.status=status
        self.code=code

def normalize_username(value):
    username=str(value or '').strip().lower()
    if not USERNAME_RE.fullmatch(username):
        raise ValueError('Username cáº§n tá»« 4-30 kÃ½ tá»±: chá»¯ a-z, sá»‘, dáº¥u cháº¥m hoáº·c gáº¡ch dÆ°á»›i.')
    return username

def rate_limit(db, scope, identity, limit, seconds):
    digest=hashlib.sha256((scope+'\0'+str(identity or 'unknown')).encode()).hexdigest()
    row=db.execute("""INSERT INTO auth_rate_limits(bucket_hash,window_started_at,request_count,expires_at)
        VALUES(%s,now(),1,now()+(%s * interval '1 second'))
        ON CONFLICT(bucket_hash) DO UPDATE SET
        window_started_at=CASE WHEN auth_rate_limits.expires_at<=now() THEN now() ELSE auth_rate_limits.window_started_at END,
        request_count=CASE WHEN auth_rate_limits.expires_at<=now() THEN 1 ELSE auth_rate_limits.request_count+1 END,
        expires_at=CASE WHEN auth_rate_limits.expires_at<=now() THEN now()+(%s * interval '1 second') ELSE auth_rate_limits.expires_at END
        RETURNING request_count""",(digest,seconds,seconds)).fetchone()
    if row['request_count']>limit:
        raise AuthorizationError('Báº¡n thao tÃ¡c quÃ¡ nhiá»u láº§n. HÃ£y chá» rá»“i thá»­ láº¡i.',429,'rate_limited')

def get_access(db, user_id):
    row=db.execute('SELECT user_id,username,full_name,status,terms_accepted_at,terms_version,privacy_version FROM profiles WHERE user_id=%s',(user_id,)).fetchone()
    if row is None:
        raise AuthorizationError('Há»“ sÆ¡ tÃ i khoáº£n chÆ°a sáºµn sÃ ng.',403,'profile_required')
    if row['status']!='active':
        raise AuthorizationError('TÃ i khoáº£n Ä‘ang bá»‹ khÃ³a.',403,'account_locked')
    roles=[r['role'] for r in db.execute('SELECT role FROM user_roles WHERE user_id=%s',(user_id,))]
    return row,roles or ['user']

def require_admin(db, user_id):
    profile,roles=get_access(db,user_id)
    if 'admin' not in roles:
        raise AuthorizationError('KhÃ´ng Ä‘Æ°á»£c phÃ©p.',403,'admin_required')
    return profile

def audit(db, actor, action, target_type, target_id=None, metadata=None, request_id=None):
    db.execute('INSERT INTO audit_logs(actor_user_id,action,target_type,target_id,metadata,request_id) VALUES(%s,%s,%s,%s,%s::jsonb,%s)',
        (actor,action,target_type,str(target_id) if target_id is not None else None,json.dumps(metadata or {}),request_id or str(uuid4())))

def public_profile(row, roles):
    return {'user_id':str(row['user_id']),'username':row['username'],'full_name':row['full_name'],
        'status':row['status'],'terms_accepted_at':row['terms_accepted_at'],
        'terms_version':row['terms_version'],'privacy_version':row['privacy_version'],'roles':roles}
