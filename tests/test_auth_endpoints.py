import unittest
from unittest.mock import patch

from app import app
from backend import auth


class FakeCursor:
    def __init__(self, row=None):
        self.row=row

    def fetchone(self):
        return self.row


class FakeDatabase:
    def __init__(self, *, username_taken=False):
        self.username_taken=username_taken
        self.statements=[]

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, sql, params=()):
        self.statements.append((sql,params))
        if 'RETURNING request_count' in sql:
            return FakeCursor({'request_count':1})
        if 'SELECT 1 FROM profiles WHERE lower(username)' in sql and self.username_taken:
            return FakeCursor({'exists':1})
        return FakeCursor()


class AuthEndpointTests(unittest.TestCase):
    user={'id':'11111111-1111-4111-8111-111111111111','email':'owner@example.com',
        'email_confirmed_at':'2026-12-22T00:00:00Z','user_metadata':{
            'username':'fuel_user','full_name':'Fuel User','terms_accepted':True,
            'terms_version':'v1','privacy_version':'v1'}}

    def setUp(self):
        app.config['TESTING']=False
        self.client=app.test_client()
        self.db=FakeDatabase()
        self.db_patch=patch('app.connect',return_value=self.db)
        self.db_patch.start()
        self.addCleanup(self.db_patch.stop)

    def test_signup_sends_supabase_signup_and_waits_for_otp(self):
        payload={'full_name':'Fuel User','username':'Fuel_User','email':'owner@example.com',
            'password':'correct-horse','password_confirmation':'correct-horse','terms_accepted':True}
        with patch.dict('os.environ',{'AUTH_OTP_TTL_SECONDS':'300'},clear=False), \
             patch('app.auth.call',return_value={'user':{'id':self.user['id']}}) as call:
            response=self.client.post('/api/auth/register',json=payload)
        self.assertEqual(response.status_code,202)
        self.assertEqual(response.get_json()['email'],'owner@example.com')
        self.assertEqual(call.call_args.args[0],'signup')
        self.assertEqual(call.call_args.kwargs['method'],'POST')
        self.assertEqual(call.call_args.kwargs['payload']['data']['username'],'fuel_user')
        self.assertFalse(any('INSERT INTO profiles' in sql for sql,_ in self.db.statements))

    def test_username_duplicate_stops_signup_before_auth_call(self):
        self.db.username_taken=True
        payload={'full_name':'Fuel User','username':'fuel_user','email':'owner@example.com',
            'password':'correct-horse','password_confirmation':'correct-horse','terms_accepted':True}
        with patch.dict('os.environ',{'AUTH_OTP_TTL_SECONDS':'300'},clear=False), \
             patch('app.auth.call') as call:
            response=self.client.post('/api/auth/register',json=payload)
        self.assertEqual(response.status_code,400)
        call.assert_not_called()

    def test_duplicate_email_is_reported_without_profile_or_role_write(self):
        payload={'full_name':'Fuel User','username':'fuel_user','email':'owner@example.com',
            'password':'correct-horse','password_confirmation':'correct-horse','terms_accepted':True}
        with patch.dict('os.environ',{'AUTH_OTP_TTL_SECONDS':'300'},clear=False), \
             patch('app.auth.call',side_effect=auth.AuthError('Email này đã có tài khoản. Hãy đăng nhập.',409)):
            response=self.client.post('/api/auth/register',json=payload)
        self.assertEqual(response.status_code,409)
        self.assertFalse(any('INSERT INTO profiles' in sql for sql,_ in self.db.statements))

    def test_correct_otp_provisions_profile_and_user_role_idempotently(self):
        result={'access_token':'access','refresh_token':'refresh','expires_in':3600,'user':self.user}
        with patch('app.auth.call',return_value=result) as call:
            response=self.client.post('/api/auth/verify-otp',json={'email':'owner@example.com','token':'123456'})
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.get_json()['access_token'],'access')
        self.assertEqual(call.call_args.args[0],'verify')
        self.assertEqual(call.call_args.kwargs['method'],'POST')
        self.assertEqual(call.call_args.kwargs['payload'],{'type':'signup','email':'owner@example.com','token':'123456'})
        profile_sql=next(sql for sql,_ in self.db.statements if 'INSERT INTO profiles' in sql)
        self.assertIn('user_id,email,username,full_name,terms_accepted_at,terms_version,privacy_version,email_verified_at',profile_sql)
        profile_params=next(params for sql,params in self.db.statements if 'INSERT INTO profiles' in sql)
        self.assertEqual(profile_params[0],self.user['id'])
        self.assertEqual(profile_sql.count('%s'),len(profile_params))
        self.assertTrue(any("INSERT INTO user_roles(user_id,role)" in sql for sql,_ in self.db.statements))

    def test_invalid_or_expired_otp_does_not_provision_database_rows(self):
        with patch('app.auth.call',side_effect=auth.AuthError('Mã xác thực không đúng hoặc đã hết hạn.',400)):
            response=self.client.post('/api/auth/verify-otp',json={'email':'owner@example.com','token':'123456'})
        self.assertEqual(response.status_code,400)
        self.assertIn('hết hạn',response.get_json()['error'])
        self.assertFalse(any('INSERT INTO profiles' in sql for sql,_ in self.db.statements))

    def test_verified_legacy_login_repairs_profile_role_without_new_auth_user(self):
        result={'access_token':'access','refresh_token':'refresh','expires_in':3600,'user':self.user}
        with patch('app.auth.call',return_value=result) as call:
            response=self.client.post('/api/auth/login',json={'identifier':'owner@example.com','password':'correct-horse'})
        self.assertEqual(response.status_code,200)
        self.assertEqual(call.call_args.args[0],'token?grant_type=password')
        self.assertEqual(call.call_args.kwargs['method'],'POST')
        self.assertTrue(any('INSERT INTO profiles' in sql for sql,_ in self.db.statements))
        self.assertTrue(any('INSERT INTO user_roles' in sql for sql,_ in self.db.statements))

    def test_wrong_password_does_not_create_account(self):
        with patch('app.auth.call',side_effect=auth.AuthError('Supabase unavailable.',401)) as call:
            response=self.client.post('/api/auth/login',json={'identifier':'owner@example.com','password':'wrong-pass'})
        self.assertEqual(response.status_code,401)
        self.assertEqual(call.call_args.args[0],'token?grant_type=password')
        self.assertEqual(call.call_args.kwargs['method'],'POST')
        self.assertFalse(any('INSERT INTO profiles' in sql for sql,_ in self.db.statements))

    def test_unverified_password_login_is_rejected(self):
        unverified={**self.user,'email_confirmed_at':None,'confirmed_at':None}
        result={'access_token':'access','refresh_token':'refresh','expires_in':3600,'user':unverified}
        with patch('app.auth.call',return_value=result):
            response=self.client.post('/api/auth/login',json={'identifier':'owner@example.com','password':'correct-horse'})
        self.assertEqual(response.status_code,403)
        self.assertFalse(any('INSERT INTO profiles' in sql for sql,_ in self.db.statements))

    def test_resend_uses_supabase_and_server_rate_limit(self):
        with patch.dict('os.environ',{'AUTH_OTP_TTL_SECONDS':'300','AUTH_OTP_RESEND_SECONDS':'60'},clear=False), \
             patch('app.auth.call',return_value={}) as call, patch('app.access.rate_limit') as rate_limit:
            response=self.client.post('/api/auth/resend-otp',json={'email':'owner@example.com'})
        self.assertEqual(response.status_code,200)
        self.assertEqual(call.call_args.args[0],'resend')
        self.assertEqual(call.call_args.kwargs['method'],'POST')
        self.assertEqual(call.call_args.kwargs['payload'],{'type':'signup','email':'owner@example.com'})
        rate_limit.assert_called_once()

    def test_refresh_session_is_forwarded_to_supabase(self):
        result={'access_token':'new-access','refresh_token':'new-refresh','expires_in':3600}
        with patch('app.auth.call',return_value=result) as call:
            response=self.client.post('/api/auth/refresh',json={'refresh_token':'old-refresh'})
        self.assertEqual(response.status_code,200)
        self.assertEqual(call.call_args.args[0],'token?grant_type=refresh_token')
        self.assertEqual(call.call_args.kwargs['method'],'POST')

    def test_recovery_request_uses_post(self):
        with patch('app.auth.call',return_value={}) as call, patch('app.access.rate_limit'):
            response=self.client.post('/api/auth/recovery',json={'email':'owner@example.com'})
        self.assertEqual(response.status_code,200)
        self.assertEqual(call.call_args.args[0].split('?',1)[0],'recover')
        self.assertEqual(call.call_args.kwargs['method'],'POST')

    def test_password_update_uses_put_after_authenticated_user_lookup(self):
        with patch('backend.auth.current_user',return_value={**self.user,'email_verified':True}), \
             patch('backend.authorization.get_access',return_value=({'email_verified_at':self.user['email_confirmed_at']},['user'])), \
             patch('app.auth.call',return_value={'id':self.user['id']}) as call:
            response=self.client.put('/api/auth/password',headers={'Authorization':'Bearer user-access'},json={'password':'new-password'})
        self.assertEqual(response.status_code,200)
        self.assertEqual(call.call_args.args[0],'user')
        self.assertEqual(call.call_args.kwargs['method'],'PUT')

    def test_logout_uses_authenticated_backend_endpoint(self):
        with patch('backend.auth.current_user',return_value={**self.user,'email_verified':True}), \
             patch('backend.authorization.get_access',return_value=({'email_verified_at':self.user['email_confirmed_at']},['user'])), \
             patch('app.auth.call',return_value={}) as call:
            response=self.client.post('/api/auth/logout',headers={'Authorization':'Bearer user-access'},json={})
        self.assertEqual(response.status_code,200)
        self.assertEqual(call.call_args.args[0],'logout')
        self.assertEqual(call.call_args.kwargs['method'],'POST')


if __name__=='__main__':
    unittest.main()
