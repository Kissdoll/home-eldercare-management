"""Safe example import and complaint scope regressions; all writes target temp demos."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from backend.app import initialize
from scripts.seed_complaint_examples import PREFIX, import_examples
from backend.v2_features import COMPLAINT_CATEGORIES, COMPLAINT_STATUS, FeatureError, list_complaints


class ComplaintExampleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / 'course.sqlite3'
        initialize(path)
        self.db = sqlite3.connect(path)
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.users = {r['username']: dict(r) for r in self.db.execute('SELECT id,role,username FROM users')}

    def test_twelve_examples_and_two_pages_with_scoped_records(self):
        db = self.db
        self.assertEqual(import_examples(db), 12)
        self.assertEqual(db.execute('SELECT COUNT(*) FROM complaints').fetchone()[0], 0)
        self.assertEqual(import_examples(db, apply=True), 12)
        self.assertEqual(import_examples(db, apply=True), 0)
        admin = self.users['admin']
        pages = [list_complaints(db, admin, page=p) for p in (1, 2)]
        items = pages[0]['complaints'] + pages[1]['complaints']
        self.assertEqual([(p['total'], p['page_size'], len(p['complaints'])) for p in pages],
                         [(12, 10, 10), (12, 10, 2)])
        self.assertEqual(len({r['id'] for r in items}), 12)
        self.assertTrue(all(r['content'].startswith(PREFIX) and r['order_id'] is None for r in items))
        self.assertEqual({r['category'] for r in items}, set(COMPLAINT_CATEGORIES))
        for status in COMPLAINT_STATUS:
            self.assertEqual(list_complaints(db, admin, status)['total'], 4)
        for role in ('elder', 'family'):
            own = list_complaints(db, self.users[role])['complaints']
            self.assertEqual(len(own), 6)
            self.assertTrue(all(r['reporter_id'] == self.users[role]['id'] for r in own))
            self.assertEqual(list_complaints(db, self.users[role+'2'])['total'], 0)
        with self.assertRaises(FeatureError):
            list_complaints(db, self.users['worker'])
        self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])

    def test_anonymous_projection_and_preservation(self):
        db = self.db
        user = self.users['elder']
        order = db.execute('SELECT id FROM orders ORDER BY id LIMIT 1').fetchone()[0]
        db.execute("INSERT INTO complaints(order_id,reporter_id,reporter_role,anonymous,category,content) "
                   "VALUES(?,?,'elder',1,?,?)", (order, user['id'], COMPLAINT_CATEGORIES[0], '原有测试数据'))
        db.commit()
        original = dict(db.execute('SELECT * FROM complaints').fetchone())
        import_examples(db, apply=True)
        self.assertEqual(original, dict(db.execute('SELECT * FROM complaints WHERE id=?', (original['id'],)).fetchone()))
        admin_rows = list_complaints(db, self.users['admin'])['complaints']
        masked = next(c for c in admin_rows if c['id'] == original['id'])
        self.assertEqual(masked['reporter_name'], '匿名反映人')
        for key in ('order_id', 'reporter_id', 'reporter_role', 'worker_name', 'elder_name', 'service_name'):
            self.assertFalse(masked[key], key)
        own = next(c for c in list_complaints(db, user)['complaints'] if c['id'] == original['id'])
        self.assertEqual((own['order_id'], own['reporter_id']), (order, user['id']))
        self.assertTrue(all(r['reporter_id'] and r['reporter_name'] for r in admin_rows if not r['anonymous']))

    def test_rollback_on_partial_failure_and_safe_repeat(self):
        db = self.db
        db.execute("CREATE TRIGGER injected_error BEFORE INSERT ON complaints "
                   "WHEN (SELECT count(*) FROM complaints)>=2 BEGIN SELECT RAISE(ABORT,'test only'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            import_examples(db, apply=True)
        self.assertEqual(db.execute('SELECT count(*) FROM complaints').fetchone()[0], 0)
        db.execute('DROP TRIGGER injected_error')
        self.assertEqual(import_examples(db, apply=True), 12)
        db.execute('UPDATE complaints SET resolution_note=? WHERE id=1', ('后续测试处理',))
        db.commit()
        self.assertEqual(import_examples(db, apply=True), 0)
        self.assertEqual(db.execute('SELECT resolution_note FROM complaints WHERE id=1').fetchone()[0], '后续测试处理')

    def test_refuses_custom_account_set_and_changed_credentials(self):
        db = self.db
        db.execute("UPDATE users SET salt='changed-in-test' WHERE username='elder'")
        db.commit()
        with self.assertRaises(ValueError):
            import_examples(db, apply=True)
        db.execute("INSERT INTO users(username,name,role,salt,password_hash) VALUES('custom','测试','family','x','y')")
        db.commit()
        with self.assertRaises(ValueError):
            import_examples(db, apply=True)
        self.assertEqual(db.execute('SELECT count(*) FROM complaints').fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
