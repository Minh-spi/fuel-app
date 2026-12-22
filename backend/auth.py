"""Small Supabase Auth REST client. Never logs tokens, passwords, or responses."""
import json
import logging
import os
import re
import hashlib
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)


class AuthConfigurationError(RuntimeError):
    pass


class AuthError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def public_config():
    url = os.environ.get('SUPABASE_URL', '').strip().rstrip('/')
    key = (os.environ.get('SUPABASE_ANON_KEY') or os.environ.get('SUPABASE_PUBLISHABLE_KEY') or '').strip()
    if not url.startswith('https://') or not key:
        raise AuthConfigurationError('Thiếu SUPABASE_URL hoặc SUPABASE_ANON_KEY trong Environment Variables.')
    return url, key


def _safe_endpoint(path, *, admin=False):
    endpoint = path.split('?', 1)[0].strip('/')
    if admin:
        endpoint = 'admin/' + endpoint
        endpoint = re.sub(r'^(admin/users)/[^/]+(/logout)$', r'\1/:user_id\2', endpoint)
    return '/auth/v1/' + endpoint


def _safe_error_code(details):
    for key in ('code', 'error_code'):
        value = details.get(key) if isinstance(details, dict) else None
        if isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,80}', value):
            return value
    return 'http_error'


def call(path, *, method, payload=None, token=None):
    url, key = public_config()
    endpoint = _safe_endpoint(path)
    body = None if payload is None else json.dumps(payload, separators=(',', ':')).encode()
    headers = {'apikey': key, 'Accept': 'application/json'}
    if body is not None:
        headers['Content-Type'] = 'application/json'
    if token:
        headers['Authorization'] = 'Bearer ' + token
    request = Request(url + '/auth/v1/' + path.lstrip('/'), data=body, headers=headers, method=method)
    try:
        with urlopen(request, timeout=8) as response:
            content = response.read(128_001)
            if len(content) > 128_000:
                logger.warning('Supabase Auth request method=%s endpoint=%s status=%s error_code=response_too_large', method, endpoint, response.status)
                raise AuthError('Phản hồi đăng nhập quá lớn.', 502)
            logger.info('Supabase Auth request method=%s endpoint=%s status=%s', method, endpoint, response.status)
            return json.loads(content) if content else {}
    except HTTPError as error:
        try:
            details = json.loads(error.read(16_384))
        except Exception:
            details = {}
        code = error.code
        safe_code = _safe_error_code(details)
        logger.warning('Supabase Auth request method=%s endpoint=%s status=%s error_code=%s', method, endpoint, code, safe_code)
        detail_text = ' '.join(str(details.get(key, '')) for key in ('msg', 'message', 'error_description', 'error')).lower()
        if code in (401, 403):
            message = 'Email hoặc mật khẩu chưa đúng, hoặc phiên đăng nhập đã hết hạn.'
        elif code == 429:
            message = 'Thử đăng nhập quá nhiều lần. Hãy chờ rồi thử lại.'
        elif 'not confirmed' in detail_text or 'email_not_confirmed' in detail_text:
            message = 'Email chưa được xác thực. Hãy xác thực email trước khi đăng nhập.'
        elif 'expired' in detail_text or 'invalid token' in detail_text or 'invalid otp' in detail_text:
            message = 'Mã xác thực không đúng hoặc đã hết hạn.'
        elif 'already registered' in str(details).lower():
            message = 'Email này đã có tài khoản. Hãy đăng nhập.'
        elif 'password' in str(details).lower():
            message = 'Mật khẩu cần có ít nhất 8 ký tự.'
        else:
            message = 'Supabase Auth chưa xử lý được yêu cầu. Kiểm tra cấu hình Auth và thử lại.'
        raise AuthError(message, 401 if code in (400, 401, 403) else code) from None
    except (URLError, TimeoutError, OSError):
        logger.warning('Supabase Auth request method=%s endpoint=%s status=0 error_code=network_error', method, endpoint)
        raise AuthError('Không kết nối được Supabase Auth. Hãy thử lại sau.', 503) from None
    except AuthError:
        raise
    except (ValueError, json.JSONDecodeError):
        logger.warning('Supabase Auth request method=%s endpoint=%s status=502 error_code=invalid_response', method, endpoint)
        raise AuthError('Phản hồi Supabase Auth không hợp lệ.', 502) from None


def current_user(token):
    if not token:
        return None
    try:
        result = call('user', method='GET', token=token)
    except AuthError as error:
        if error.status == 401:
            return None
        raise
    user_id = result.get('id')
    if not user_id:
        return None
    return {'id': user_id, 'email': result.get('email', ''),
        'email_verified': bool(result.get('email_confirmed_at') or result.get('confirmed_at')),
        'email_confirmed_at':result.get('email_confirmed_at') or result.get('confirmed_at'),
        'user_metadata':result.get('user_metadata') or {}}


def service_call(path, *, method, payload=None):
    """Supabase Admin API; service key is server-only and never returned or logged."""
    url = os.environ.get('SUPABASE_URL', '').strip().rstrip('/')
    key = os.environ.get('SUPABASE_SERVICE_ROLE_KEY', '').strip()
    if not url.startswith('https://') or not key:
        raise AuthConfigurationError('Chưa cấu hình Supabase Admin API phía server.')
    body = None if payload is None else json.dumps(payload, separators=(',', ':')).encode()
    headers = {'apikey': key, 'Authorization': 'Bearer ' + key, 'Accept': 'application/json'}
    if body is not None: headers['Content-Type'] = 'application/json'
    endpoint = _safe_endpoint(path, admin=True)
    request_endpoint = '/auth/v1/admin/' + path.lstrip('/')
    req = Request(url + request_endpoint, data=body, headers=headers, method=method)
    try:
        with urlopen(req, timeout=8) as response:
            content=response.read(512001)
            if len(content)>512000:
                logger.warning('Supabase Auth Admin request method=%s endpoint=%s status=%s error_code=response_too_large', method, endpoint, response.status)
                raise AuthError('Phản hồi quản trị Supabase quá lớn.',502)
            logger.info('Supabase Auth Admin request method=%s endpoint=%s status=%s', method, endpoint, response.status)
            return json.loads(content) if content else {}
    except HTTPError as error:
        try:
            details=json.loads(error.read(16_384))
        except Exception:
            details={}
        logger.warning('Supabase Auth Admin request method=%s endpoint=%s status=%s error_code=%s', method, endpoint, error.code, _safe_error_code(details))
        if error.code == 429: raise AuthError('Thao tác đang quải; vui lòng thử lại sau.',429) from None
        raise AuthError('Supabase Admin API chưa xử lý được yêu cầu.',502) from None
    except (URLError, TimeoutError, OSError):
        logger.warning('Supabase Auth Admin request method=%s endpoint=%s status=0 error_code=network_error', method, endpoint)
        raise AuthError('Không kết nối được Supabase Admin API.',503) from None


    except AuthError:
        raise
    except (ValueError, json.JSONDecodeError):
        logger.warning('Supabase Auth Admin request method=%s endpoint=%s status=502 error_code=invalid_response', method, endpoint)
        raise AuthError('Invalid Supabase Admin API response.',502) from None

def send_password_reset(email, redirect_to):
    return call('recover', method='POST', payload={'email':email,'gotrue_meta_security':{},'redirect_to':redirect_to})
