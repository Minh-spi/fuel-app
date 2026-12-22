import unittest
import io
import json
from urllib.error import HTTPError
from urllib.parse import urlsplit, parse_qs
from unittest.mock import patch

from app import app
from backend import auth


class FakeAuthResponse:
    status=200
    def __enter__(self): return self
    def __exit__(self,*_args): return False
    def read(self,_size=-1): return b'{}'


class AuthTests(unittest.TestCase):
    def test_auth_endpoints_send_explicit_http_methods_headers_and_payloads(self):
        cases=[
            ('signup','POST',{'email':'user@example.com','password':'pw'},None,'/auth/v1/signup',{}),
            ('token?grant_type=password','POST',{'email':'user@example.com','password':'pw'},None,'/auth/v1/token',{'grant_type':['password']}),
            ('token?grant_type=refresh_token','POST',{'refresh_token':'refresh'},None,'/auth/v1/token',{'grant_type':['refresh_token']}),
            ('verify','POST',{'type':'signup','email':'user@example.com','token':'123456'},None,'/auth/v1/verify',{}),
            ('resend','POST',{'type':'signup','email':'user@example.com'},None,'/auth/v1/resend',{}),
            ('recover?redirect_to=https%3A%2F%2Ffuel.example%2Frecovery','POST',{'email':'user@example.com'},None,'/auth/v1/recover',{'redirect_to':['https://fuel.example/recovery']}),
            ('logout','POST',None,'user-access','/auth/v1/logout',{}),
            ('user','GET',None,'user-access','/auth/v1/user',{}),
            ('user','PUT',{'password':'new-password'},'user-access','/auth/v1/user',{}),
        ]
        with patch.dict('os.environ',{'SUPABASE_URL':'https://example.supabase.co','SUPABASE_ANON_KEY':'public-key'},clear=False):
            for path,method,payload,token,expected_path,expected_query in cases:
                with self.subTest(path=path,method=method), patch('backend.auth.urlopen',return_value=FakeAuthResponse()) as urlopen_mock:
                    auth.call(path,method=method,payload=payload,token=token)
                    request=urlopen_mock.call_args.args[0]
                    parsed=urlsplit(request.full_url)
                    self.assertEqual(request.get_method(),method)
                    self.assertEqual(parsed.path,expected_path)
                    self.assertEqual(parse_qs(parsed.query),expected_query)
                    self.assertEqual(request.get_header('Apikey'),'public-key')
                    self.assertEqual(request.get_header('Accept'),'application/json')
                    self.assertEqual(request.get_header('Authorization'),'Bearer '+token if token else None)
                    if payload is None:
                        self.assertIsNone(request.data)
                        self.assertIsNone(request.get_header('Content-type'))
                    else:
                        self.assertEqual(request.get_header('Content-type'),'application/json')
                        self.assertEqual(json.loads(request.data),payload)

    def test_admin_logout_uses_post_and_redacts_user_id_from_logs(self):
        user_id='11111111-1111-4111-8111-111111111111'
        with patch.dict('os.environ',{'SUPABASE_URL':'https://example.supabase.co','SUPABASE_SERVICE_ROLE_KEY':'service-secret'},clear=False), \
             patch('backend.auth.urlopen',return_value=FakeAuthResponse()) as urlopen_mock, \
             self.assertLogs('backend.auth',level='INFO') as captured:
            auth.service_call('users/'+user_id+'/logout',method='POST')
        request=urlopen_mock.call_args.args[0]
        self.assertEqual(request.get_method(),'POST')
        self.assertEqual(urlsplit(request.full_url).path,'/auth/v1/admin/users/'+user_id+'/logout')
        self.assertEqual(request.get_header('Apikey'),'service-secret')
        self.assertEqual(request.get_header('Authorization'),'Bearer service-secret')
        self.assertNotIn(user_id,' '.join(captured.output))
        self.assertNotIn('service-secret',' '.join(captured.output))

    def test_supabase_error_logs_only_safe_code_and_request_metadata(self):
        error_body=json.dumps({'error_code':'invalid_grant','message':'sensitive-password-and-otp'}).encode()
        failure=HTTPError('https://example.supabase.co/auth/v1/token',400,'Bad Request',{},io.BytesIO(error_body))
        with patch.dict('os.environ',{'SUPABASE_URL':'https://example.supabase.co','SUPABASE_ANON_KEY':'public-key'},clear=False), \
             patch('backend.auth.urlopen',side_effect=failure), \
             self.assertLogs('backend.auth',level='WARNING') as captured:
            with self.assertRaises(auth.AuthError):
                auth.call('token?grant_type=password',method='POST',payload={'password':'sensitive-password-and-otp'})
        logs=' '.join(captured.output)
        self.assertIn('method=POST',logs)
        self.assertIn('endpoint=/auth/v1/token',logs)
        self.assertIn('status=400',logs)
        self.assertIn('error_code=invalid_grant',logs)
        self.assertNotIn('sensitive-password-and-otp',logs)
    def test_public_config_uses_only_public_auth_key(self):
        with patch.dict('os.environ', {'SUPABASE_URL':'https://example.supabase.co','SUPABASE_ANON_KEY':'public-key'}, clear=False):
            self.assertEqual(auth.public_config(),('https://example.supabase.co','public-key'))
        with patch.dict('os.environ', {'SUPABASE_URL':'http://example.supabase.co','SUPABASE_ANON_KEY':'public-key'}, clear=False):
            with self.assertRaises(auth.AuthConfigurationError):auth.public_config()

    def test_browser_config_does_not_include_supabase_credentials_and_gates_otp(self):
        with patch.dict('os.environ', {'SUPABASE_URL':'https://example.supabase.co','SUPABASE_ANON_KEY':'public-key','AUTH_OTP_TTL_SECONDS':'300','AUTH_OTP_RESEND_SECONDS':'60'}, clear=False):
            result=app.test_client().get('/api/config').get_json()
        self.assertTrue(result['otp_enabled'])
        self.assertEqual(result['otp_ttl_seconds'],300)
        self.assertNotIn('supabase_url',result)
        self.assertNotIn('supabase_anon_key',result)

    def test_data_api_requires_a_verified_session(self):
        app.config['TESTING']=False
        client=app.test_client()
        self.assertEqual(client.get('/api/state').status_code,401)
        self.assertEqual(client.post('/api/vehicles',json={'name':'No session'}).status_code,401)

    def test_user_lookup_returns_only_supabase_identity(self):
        with patch('backend.auth.call',return_value={'id':'11111111-1111-4111-8111-111111111111','email':'owner@example.com','email_confirmed_at':'2026-01-01T00:00:00Z','user_metadata':{'secret':'ignored'}}):
            self.assertEqual(auth.current_user('valid-token'),{'id':'11111111-1111-4111-8111-111111111111','email':'owner@example.com','email_verified':True,
                'email_confirmed_at':'2026-01-01T00:00:00Z','user_metadata':{'secret':'ignored'}})
        with patch('backend.auth.call',side_effect=auth.AuthError('expired',401)):
            self.assertIsNone(auth.current_user('expired-token'))


if __name__=='__main__':unittest.main()
