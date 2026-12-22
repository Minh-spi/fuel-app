import os
import unittest
from unittest.mock import patch

from scripts.project_target import ProjectTargetError, validate_project_target


class ProjectTargetTests(unittest.TestCase):
    def test_accepts_matching_pooler_and_project_urls(self):
        values = {
            'SUPABASE_URL': 'https://newproject123.supabase.co',
            'MIGRATION_DATABASE_URL': 'postgresql://postgres.newproject123:secret@aws-0.pooler.supabase.com:5432/postgres',
            'DATABASE_URL': 'postgresql://fuel_runtime.newproject123:secret@aws-0.pooler.supabase.com:6543/postgres',
        }
        with patch.dict(os.environ, values, clear=False):
            self.assertEqual(validate_project_target('newproject123', require_runtime_url=True), 'newproject123')

    def test_rejects_stale_runtime_project_without_showing_url(self):
        values = {
            'SUPABASE_URL': 'https://newproject123.supabase.co',
            'MIGRATION_DATABASE_URL': 'postgresql://postgres.newproject123:secret@aws-0.pooler.supabase.com:5432/postgres',
            'DATABASE_URL': 'postgresql://fuel_runtime.oldproject456:verysecret@aws-0.pooler.supabase.com:6543/postgres',
        }
        with patch.dict(os.environ, values, clear=False):
            with self.assertRaises(ProjectTargetError) as caught:
                validate_project_target('newproject123', require_runtime_url=True)
        self.assertNotIn('verysecret', str(caught.exception))
        self.assertIn('DATABASE_URL', str(caught.exception))

    def test_rejects_when_project_ref_is_missing(self):
        with self.assertRaises(ProjectTargetError):
            validate_project_target('')


class ReservedUsernameMigrationTests(unittest.TestCase):
    def test_seed_values_match_username_constraint(self):
        from pathlib import Path
        import re

        migration = Path(__file__).resolve().parents[1] / 'migrations' / '004_user_profiles_roles_audit.sql'
        text = migration.read_text(encoding='utf-8')
        block = text.split('INSERT INTO reserved_usernames(username) VALUES', 1)[1].split(';', 1)[0]
        values = re.findall(r"\('([^']+)'\)", block)
        self.assertTrue(values)
        self.assertEqual(len(values), len(set(values)))
        self.assertTrue(all(re.fullmatch(r'[a-z0-9._]{4,30}', value) for value in values), values)
        self.assertNotIn('api', values)


if __name__ == '__main__':
    unittest.main()
