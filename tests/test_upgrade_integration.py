"""Integration regressions beyond the upstream v2 suite."""
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
import unittest
from backend.app import initialize, database, BASE
from backend.migration import default_database, seed_local_demo_examples
from tests.test_app import V2WorkflowTests, future_slot

FIXTURE=Path(__file__).resolve().parent/'legacy_v1'

class IntegrationMigrationTests(unittest.TestCase):
    def test_copy_preserves_legacy_and_added_roles(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp); data=root/'data'; data.mkdir()
            legacy=data/'eldercare.sqlite3'
            with closing(sqlite3.connect(legacy)) as db:
                for f in ('schema.sql','seed.sql','profile.sql','feedback.sql','chat.sql','service_catalog.sql'):
                    db.executescript((FIXTURE/f).read_text('utf-8'))
                db.execute("UPDATE orders SET note='original' WHERE id=4")
                db.execute("INSERT INTO service_feedback(order_id,rating,comment) VALUES(4,5,'original review')")
                db.execute("CREATE TABLE order_imports(name TEXT PRIMARY KEY)")
                db.execute("INSERT INTO order_imports VALUES('community-orders-200-v1')")
                db.commit()
            before=legacy.read_bytes()
            upgraded=default_database(root); initialize(upgraded); initialize(upgraded)
            self.assertEqual(legacy.read_bytes(),before)
            self.assertEqual(default_database(root),upgraded)
            with closing(sqlite3.connect(upgraded)) as db:
                self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
                self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])
                self.assertEqual(db.execute('SELECT note FROM orders WHERE id=4').fetchone()[0],'original')
                self.assertEqual(db.execute('SELECT comment FROM service_feedback WHERE order_id=4').fetchone()[0],'original review')
                self.assertEqual(db.execute('SELECT role FROM users WHERE id=1').fetchone()[0],'family')
                self.assertEqual(db.execute("SELECT count(*) FROM users WHERE role='elder'").fetchone()[0],2)
                self.assertTrue(db.execute('SELECT visit_code FROM orders WHERE id=3').fetchone()[0])
                self.assertEqual(db.execute('SELECT count(*) FROM order_imports').fetchone()[0],1)
                self.assertEqual(db.execute('SELECT count(*) FROM orders').fetchone()[0],5)
                self.assertEqual(db.execute('SELECT count(*) FROM elders WHERE id<=3 AND user_id IS NOT NULL').fetchone()[0],0)

    def test_unified_entry_seeds_only_new_examples_once(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp); data=root/'data'; data.mkdir()
            legacy=data/'eldercare.sqlite3'
            with closing(sqlite3.connect(legacy)) as db:
                for f in ('schema.sql','seed.sql','profile.sql','feedback.sql','chat.sql','service_catalog.sql'):
                    db.executescript((FIXTURE/f).read_text('utf-8'))
            upgraded=default_database(root); initialize(upgraded)
            with database(upgraded,write=True) as db:
                old=[tuple(row) for row in db.execute('SELECT * FROM orders ORDER BY id')]
                self.assertEqual(seed_local_demo_examples(db,BASE),6)
                self.assertEqual(seed_local_demo_examples(db,BASE),0)
                self.assertEqual([tuple(row) for row in db.execute('SELECT * FROM orders WHERE id<=5 ORDER BY id')],old)
                self.assertEqual(db.execute('SELECT count(*) FROM orders').fetchone()[0],11)
                self.assertEqual(db.execute('SELECT count(*) FROM recurring_plans').fetchone()[0],1)
                self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])


# Reuse the test server setup without collecting the complete upstream class twice.
class IntegrationPrivacyTests(unittest.TestCase):
    setUp=V2WorkflowTests.setUp
    tearDown=V2WorkflowTests.tearDown
    client=V2WorkflowTests.client
    def test_pending_family_cannot_read_sensitive_profile(self):
        family=self.client('family2')
        state,link=family.req('/api/profile/elders/link',{'elder_username':'elder','relationship':'家属'})
        self.assertEqual(state,201)
        _,rows=family.req('/api/profile/elders')
        row=next(r for r in rows if r['id']==link['id'])
        self.assertEqual(row['address'],'');self.assertEqual(row['phone'],'');self.assertIsNone(row['age'])
        _,details=family.req('/api/profile/elders/'+str(link['id']))
        self.assertIsNone(details['visit_brief']); self.assertEqual(details['notes'],'')
        self.assertEqual(family.req('/api/orders',{'elder_id':link['id'],'service_id':1,'slot':future_slot(8,11)})[0],403)
    def test_public_verification_limit(self):
        anon=self.client()
        for _ in range(15): self.assertEqual(anon.req('/api/public/verify?code=000000')[0],200)
        self.assertEqual(anon.req('/api/public/verify?code=000000')[0],429)

# unittest discovery should not collect the imported upstream test class again.
del V2WorkflowTests
