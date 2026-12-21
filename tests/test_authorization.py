import unittest
from backend.authorization import normalize_username

class UsernamePolicyTests(unittest.TestCase):
    def test_normalizes_case_and_accepts_allowed_chars(self):
        self.assertEqual(normalize_username('Fuel.User_12'),'fuel.user_12')

    def test_rejects_invalid_lengths_and_characters(self):
        for value in ('abc','a'*31,'has space','has-dash','đăngnhập',''):
            with self.subTest(value=value),self.assertRaises(ValueError): normalize_username(value)

if __name__=='__main__': unittest.main()
