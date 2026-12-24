import os
import unittest
from unittest.mock import patch

from app import app


class AuthenticationRemovalTests(unittest.TestCase):
    def setUp(self):
        app.config['TESTING'] = True
        self.client = app.test_client()

    def test_authentication_endpoints_are_removed(self):
        for path in ('/api/auth/login', '/api/auth/register', '/api/auth/verify-otp', '/api/config'):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 404)

    def test_personal_api_is_blocked_when_running_on_vercel(self):
        with patch.dict(os.environ, {'VERCEL': '1'}):
            response = self.client.get('/api/state')
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.get_json()['code'], 'local_only')


if __name__ == '__main__':
    unittest.main()
