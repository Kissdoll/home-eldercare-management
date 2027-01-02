"""Integration tests for the community administrator's opt-in contact directory."""
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from backend import app
from tests.test_app import Client


class AdminContactDirectoryTests(unittest.TestCase):
    directory = '/api/support/accounts?include_all=1'
    history = '/api/support/accounts'

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db_path = Path(temp.name) / 'contacts-test.sqlite3'
        app.initialize(self.db_path)
        server = app.ServiceServer(('127.0.0.1', 0), self.db_path)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.base = f'http://127.0.0.1:{server.server_port}'

    def login(self, username):
        client = Client(self.base)
        self.assertEqual(client.login(username)[0], 200)
        return client

    def test_directory_covers_all_roles_without_exposing_profiles_or_creating_messages(self):
        admin = self.login('admin')
        with closing(sqlite3.connect(self.db_path)) as db:
            registered = db.execute(
                "SELECT id,name,role FROM users WHERE role IN ('elder','family','worker') ORDER BY id"
            ).fetchall()
            before = db.execute('SELECT count(*) FROM support_messages').fetchone()[0]
        status, rows = admin.req(self.directory)
        self.assertEqual(status, 200)
        self.assertEqual(sorted((r['id'], r['name'], r['role']) for r in rows), registered)
        self.assertEqual({r['role_label'] for r in rows}, {'老人本人','家属','服务人员'})
        self.assertTrue(all(set(r) == {'id','name','role','role_label','preview','unread','created_at'} for r in rows))
        inactive = [r for r in rows if not r['created_at']]
        self.assertTrue(inactive)
        self.assertTrue(all((r['unread'],r['preview'],r['created_at']) == (0,'','') for r in inactive))
        self.assertEqual([r['id'] for r in inactive], sorted(r['id'] for r in inactive))
        self.assertEqual([r for r in rows if r['created_at']], admin.req(self.history)[1])
        self.assertEqual(admin.req(self.history+'?include_all=0'), admin.req(self.history))
        with closing(sqlite3.connect(self.db_path)) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM support_messages').fetchone()[0], before)

    def test_admin_starts_new_chat_and_keeps_latest_conversations_first(self):
        admin, family, elder = [self.login(who) for who in ('admin','family','elder')]
        family_id = family.req('/api/session')[1]['id']
        elder_id = elder.req('/api/session')[1]['id']
        url = f'/api/support/{family_id}/chat/general'
        self.assertEqual(admin.req(url)[1]['messages'], [])
        self.assertEqual(admin.req(url, {'body':'测试：预约提示','request_id':uuid4().hex})[0],201)
        self.assertEqual(family.req(self.history)[1][0]['unread'],1)
        self.assertEqual(family.req(url)[1]['messages'][0]['body'],'测试：预约提示')
        self.assertEqual(elder.req(url)[0],404)
        self.assertEqual(elder.req(f'/api/support/{elder_id}/chat/general', {
            'body':'测试：新咨询','request_id':uuid4().hex
        })[0],201)
        _, rows = admin.req(self.directory)
        self.assertEqual([r['id'] for r in rows[:2]],[elder_id, family_id])
        self.assertEqual([r['unread'] for r in rows[:2]],[1,0])
        self.assertEqual([r for r in rows if r['created_at']], admin.req(self.history)[1])

    def test_only_community_admin_can_list_contacts(self):
        self.assertEqual(Client(self.base).req(self.directory)[0],401)
        for role in ('elder','family','worker'):
            with self.subTest(role=role):
                client = self.login(role)
                self.assertEqual(client.req(self.directory)[0],403)
                status, contacts = client.req(self.history)
                self.assertEqual(status, 200)
                self.assertEqual([row['role'] for row in contacts], ['admin'])
        self.assertEqual(self.login('admin').req(self.history+'?include_all=typo')[0],400)
