import concurrent.futures
from datetime import datetime, timedelta
from http.cookiejar import CookieJar
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.parse import urlencode
from uuid import uuid4
from urllib.request import HTTPCookieProcessor, Request, build_opener
import base64
import json
from contextlib import closing
import sqlite3
import unittest

from backend.app import LOCAL_TIME, ServiceServer, initialize
from backend.migration import table_exists
from tests.test_app import fixture_identity, fixture_signature

FIXTURE=Path(__file__).resolve().parent/"legacy_v1"

def initialize_legacy_test(path):
    with closing(sqlite3.connect(path)) as db:
        for name in ("schema.sql","seed.sql","profile.sql","feedback.sql","chat.sql","service_catalog.sql"):
            db.executescript((FIXTURE/name).read_text("utf-8"))
    initialize(path)
    # Isolate original three legacy objects; new synthetic preview accounts tested separately.
    with closing(sqlite3.connect(path)) as db:
        db.execute("DELETE FROM elder_access WHERE elder_id>3")
        db.commit()


class Client:
    def __init__(self, url):
        self.base = url
        self.opener = build_opener(HTTPCookieProcessor(CookieJar()))

    def request(self, path, data=None):
        content = json.dumps(data).encode() if data is not None else None
        headers = {'Content-Type':'application/json'} if content else {}
        request = Request(self.base+'/api/'+path, data=content, headers=headers)
        try:
            response = self.opener.open(request, timeout=8)
        except HTTPError as exc:
            response = exc
        with response:
            if response.headers.get_content_type()=='image/jpeg':
                return response.status,response.read()
            return response.status, json.load(response)

class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name)/'fresh.sqlite3'
        initialize_legacy_test(self.db)
        self.server = ServiceServer(('127.0.0.1',0),self.db)
        self.thread = Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_server)
        self.url = f'http://127.0.0.1:{self.server.server_port}'
        self.resident = self.login('resident')
        self.admin = self.login('admin')
        self.worker = self.login('worker')
        self.slot = (datetime.now(LOCAL_TIME)+timedelta(days=12)).replace(hour=10,minute=0).strftime('%Y-%m-%dT%H:%M')

    def stop_server(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()

    def login(self, username):
        c = Client(self.url)
        self.expect(c,'login',200,{'username':username,'password':'Demo2027!'})
        return c

    def expect(self, client, path, status, data=None):
        code, body = client.request(path,data)
        self.assertEqual(status,code,body)
        return body

    def create(self, elder=1, slot=None):
        result = self.expect(self.resident,'orders',201,{'elder_id':elder,'service_id':1,'slot':slot or self.slot})
        return result['id']

    def step(self, client, oid, action, expected, data=None):
        if action=='start':
            order=self.expect(self.resident,f'orders/{oid}',200)
            self.expect(self.resident,f'orders/{oid}/arrival',200,{'visit_code':order['visit_code']})
        result = self.expect(client,f'orders/{oid}/{action}',200,data or {})
        if expected:
            self.assertEqual(expected,result['status'])
        return result

    def test_complete_workflow_and_persistence(self):
        oid = self.create()
        self.step(self.admin,oid,'approve','approved')
        self.step(self.admin,oid,'assign','assigned',{'worker_id':3})
        accepted = self.step(self.worker,oid,'accept','accepted')
        self.assertNotIn('start',{item['key'] for item in accepted['actions']})
        self.assertNotIn('visit',{item['key'] for item in accepted['actions']})
        self.expect(self.resident,f'orders/{oid}/confirm',409,{})
        started = self.step(self.worker,oid,'start','submitted')
        self.assertIn('visit',{item['key'] for item in started['actions']})
        self.step(self.worker,oid,'visit','submitted',{'outcome':'completed','note':'完成助洁'})
        self.expect(self.worker,f'orders/{oid}/visit',409,{'outcome':'completed','note':'重复记录'})
        final = self.step(self.resident,oid,'confirm','closed')
        self.assertEqual(final['outcome'],'completed')
        self.assertEqual([e['action'] for e in final['events']],['confirm','visit','start','accept','assign','approve','create'])
        self.assertEqual(self.expect(self.worker,f'orders/{oid}',200)['address'],'')
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute('SELECT status FROM orders WHERE id=?',(oid,)).fetchone()[0],'closed')
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])

    def test_resident_can_complete_started_service(self):
        oid = self.create()
        self.step(self.admin,oid,'approve','approved')
        self.step(self.admin,oid,'assign','assigned',{'worker_id':3})
        self.step(self.worker,oid,'accept','accepted')
        self.expect(self.resident,f'orders/{oid}/start',403,{})
        self.step(self.worker,oid,'start','submitted')
        self.expect(self.worker,f'orders/{oid}/start',409,{})
        result = self.step(self.resident,oid,'confirm','closed')
        self.assertEqual(result['outcome'],'completed')
        self.assertEqual(result['visit_detail'],'家属确认服务完成。')
        self.assertTrue(result['can_review'])
        self.expect(self.worker,f'orders/{oid}/visit',409,{'outcome':'completed','note':'已结束'})

    def test_personal_profile_switch_and_password(self):
        another_session = self.login('resident')
        profile = self.expect(self.resident,'profile',200)
        self.assertEqual((profile['gender'],profile['age'],profile['phone'],profile['email']), ('',None,'',''))
        self.expect(self.resident,'profile',400,{'name':'陈宁','email':'invalid'})
        self.expect(self.resident,'profile',400,{'name':'陈宁','age':151})
        self.expect(self.resident,'profile',409,{'name':'陈宁','username':'admin'})
        updated = self.expect(self.resident,'profile',200,{
            'name':'陈宁同学','username':'resident-new','gender':'女','age':42,
            'phone':'010-12345678','email':'chen@example.test','role':'admin'
        })
        self.assertEqual((updated['username'],updated['gender'],updated['age']), ('resident-new','女',42))
        self.expect(Client(self.url),'login',401,{'username':'resident','password':'Demo2027!'})
        self.expect(Client(self.url),'login',200,{'username':'resident-new','password':'Demo2027!'})
        self.assertEqual(updated['role'],'family')
        self.assertEqual(self.expect(another_session,'profile',200),updated)
        self.assertEqual(self.expect(self.admin,'profile',200)['name'],'林岚')

        self.expect(self.resident,'login',401,{'username':'worker','password':'invalid'})
        self.assertEqual(self.expect(self.resident,'session',200)['username'],'resident-new')
        fields = {'current_password':'invalid','new_password':' New-Password-2027 ',
                  'confirm_password':' New-Password-2027 '}
        self.expect(self.resident,'profile/password',400,fields)
        self.expect(self.resident,'profile/password',400,{
            **fields,'current_password':'Demo2027!','confirm_password':'mismatch'
        })
        self.expect(self.resident,'profile/password',200,{**fields,'current_password':'Demo2027!'})
        self.assertIsNone(self.expect(self.resident,'session',200))
        self.expect(another_session,'profile',401)
        self.expect(self.resident,'login',401,{'username':'resident-new','password':'Demo2027!'})
        self.expect(self.resident,'login',200,{'username':'resident-new','password':fields['new_password']})
        self.assertEqual(self.expect(self.resident,'profile',200),updated)
        self.expect(self.resident,'login',200,{'username':'worker','password':'Demo2027!'})
        self.assertEqual(self.expect(self.resident,'profile',200)['role'],'worker')
        self.expect(self.resident,'profile/password',400,fields)

    def test_authorization_and_logout(self):
        oid = self.create()
        other = self.login('resident2')
        self.expect(Client(self.url),'orders',401)
        self.expect(other,f'orders/{oid}',404)
        self.expect(self.worker,f'orders/{oid}',404)
        self.expect(self.resident,f'orders/{oid}/approve',403,{})
        self.expect(other,'orders',403,{'elder_id':1,'service_id':1,'slot':self.slot})
        self.expect(self.resident,'logout',200,{})
        self.expect(self.resident,'orders',401)

    def test_reject_cancel_and_illegal_transition(self):
        oid = self.create()
        self.expect(self.resident,f'orders/{oid}/confirm',409,{})
        self.expect(self.admin,f'orders/{oid}/reject',400,{})
        self.step(self.admin,oid,'reject','rejected',{'note':'该时段人手不足'})
        oid = self.create()
        self.step(self.admin,oid,'approve','approved')
        self.step(self.resident,oid,'cancel','cancelled')
        self.expect(self.admin,f'orders/{oid}/assign',409,{'worker_id':3})

    def test_duplicate_and_reassignment(self):
        first = self.create()
        self.expect(self.resident,'orders',409,{'elder_id':1,'service_id':1,'slot':self.slot})
        second = self.create(elder=3)
        self.step(self.admin,first,'approve','approved')
        self.step(self.admin,second,'approve','approved')
        self.step(self.admin,first,'assign','assigned',{'worker_id':3})
        self.expect(self.admin,f'orders/{second}/assign',409,{'worker_id':3})
        self.step(self.worker,first,'decline',None,{'note':'临时请假'})
        self.expect(self.worker,f'orders/{first}',404)
        self.step(self.admin,first,'assign','assigned',{'worker_id':3})
        self.step(self.admin,first,'reassign','assigned',{'worker_id':4,'note':'调整排班'})
        self.step(self.admin,second,'assign','assigned',{'worker_id':3})
        worker2 = self.login('worker2')
        self.step(worker2,first,'accept','accepted')
        self.step(worker2,first,'visit','submitted',{'outcome':'failed','note':'到达后无人应答'})
        result = self.step(self.resident,first,'confirm','closed')
        self.assertEqual(result['outcome'],'failed')
        self.assertFalse(result['can_review'])
        self.expect(self.resident,f'orders/{first}/review',409,{'rating':3})

    def test_concurrent_dispatch(self):
        first, second = self.create(), self.create(elder=3)
        for oid in (first, second):
            self.step(self.admin,oid,'approve','approved')
        other_admin_session = self.login('admin')
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            work = [(self.admin,first),(other_admin_session,second)]
            futures=[pool.submit(c.request,f'orders/{oid}/assign',{'worker_id':3}) for c,oid in work]
            self.assertEqual(sorted(f.result()[0] for f in futures),[200,409])
        states = [self.expect(self.admin,f'orders/{oid}',200)['status'] for oid in (first,second)]
        self.assertEqual(sorted(states),['approved','assigned'])

    def test_combined_order_filters_and_role_scope(self):
        order = self.expect(self.admin,'orders/4',200)
        day = order['slot'][:10]
        fields = {'start_date':day,'end_date':day,'service_id':3,'worker_id':3,'status':'closed'}
        query = 'orders?' + urlencode(fields)
        response = self.expect(self.admin,query,200)
        self.assertEqual([r['id'] for r in response['orders']],[4])
        self.assertEqual(response['counts'],{'closed':1})
        self.assertEqual(self.expect(self.resident,query,200)['total'],1)
        self.assertEqual(self.expect(self.login('resident2'),query,200)['total'],0)
        unassigned = self.expect(self.admin,'orders?worker_id=unassigned&service_id=1',200)
        self.assertEqual({row['id'] for row in unassigned['orders']},{1,5})
        self.expect(self.admin,'orders?start_date=2026-02-31',400)
        self.expect(self.admin,'orders?start_date=2026-12-25&end_date=2026-12-24',400)
        self.expect(self.admin,'orders?worker_id=-1',400)

    def test_review_and_admin_followup(self):
        other = self.login('resident2')
        self.assertTrue(self.expect(self.resident,'orders/4',200)['can_review'])
        self.expect(self.resident,'orders/1/review',409,{'rating':2})
        self.expect(other,'orders/4/review',404,{'rating':2})
        self.expect(self.worker,'orders/4/review',403,{'rating':2})
        self.expect(self.resident,'orders/4/review',400,{'rating':6})
        reviewed = self.expect(self.resident,'orders/4/review',201,{'rating':2,'comment':'希望告知到达时间'})
        self.assertEqual(reviewed['review']['rating'],2)
        self.assertFalse(reviewed['can_review'])
        self.expect(self.resident,'orders/4/review',409,{'rating':4})
        self.expect(self.resident,'feedback',403)
        self.expect(self.worker,'feedback/4',403,{'status':'resolved'})
        self.assertNotIn('review',self.expect(self.worker,'orders/4',200))
        dashboard = self.expect(self.admin,'feedback?rating=low&worker_id=3&service_id=3',200)
        self.assertEqual((dashboard['total'],dashboard['average'],dashboard['low_count'],dashboard['open_count']),
                         (1,2.0,1,1))
        self.assertEqual(dashboard['reviews'][0]['comment'],'希望告知到达时间')
        self.expect(self.admin,'feedback/4',200,{'status':'resolved','note':'已回访，明确到达时间'})
        self.assertEqual(self.expect(self.admin,'feedback?followup=pending',200)['total'],0)
        done = self.expect(self.admin,'feedback?followup=resolved',200)
        self.assertEqual(done['reviews'][0]['followup_note'],'已回访，明确到达时间')
        self.assertNotIn('followup_note',self.expect(self.resident,'orders/4',200)['review'])
        self.expect(self.admin,'feedback/4',400,{'status':'unknown'})
        self.expect(self.admin,'feedback/42',404,{'status':'pending'})

    def test_upgrade_preserves_existing_database(self):
        legacy = Path(self.temp.name)/'existing.sqlite3'
        directory = FIXTURE
        with closing(sqlite3.connect(legacy)) as db:
            schema = (directory/'schema.sql').read_text(encoding='utf-8')
            for column in ('custom_service_name','custom_service_detail'):
                schema = schema.replace(f"    {column} TEXT NOT NULL DEFAULT '',\n",'')
            db.executescript(schema)
            db.executescript((directory/'seed.sql').read_text(encoding='utf-8'))
            db.execute("UPDATE orders SET note='用户原有记录' WHERE id=4")
            db.commit()
        initialize(legacy)
        with closing(sqlite3.connect(legacy)) as db:
            self.assertEqual(db.execute('SELECT note FROM orders WHERE id=4').fetchone()[0],'用户原有记录')
            self.assertEqual(db.execute('SELECT custom_service_name FROM orders WHERE id=4').fetchone()[0],'')
            self.assertEqual(db.execute('SELECT count(*) FROM account_recovery').fetchone()[0],0)
            self.assertEqual(db.execute('SELECT count(*) FROM order_chat_messages').fetchone()[0],0)
            db.execute("INSERT INTO service_feedback(order_id,rating) VALUES (4,5)")
            db.commit()
        initialize(legacy)
        with closing(sqlite3.connect(legacy)) as db:
            self.assertEqual(db.execute('SELECT rating FROM service_feedback').fetchone()[0],5)
            self.assertEqual(db.execute("SELECT count(*) FROM services WHERE name='其它'").fetchone()[0],1)

    def test_registered_resident_and_single_use_password_recovery(self):
        client = Client(self.url)
        signup = {'name':'注册演示','username':'new-resident','new_password':'FirstPass123!',
                  'confirm_password':'FirstPass123!','role':'admin'}
        self.expect(client,'register',400,{**signup,'confirm_password':'wrong'})
        self.expect(client,'register',400,signup) # new explicit role validation
        signup.update(role='user', age=40, birth_date=f'{datetime.now(LOCAL_TIME).year-40}-01-01')
        created = self.expect(client,'register',201,signup)
        self.expect(client,'register',409,signup)
        self.expect(client,'profile',401)
        credentials = {'username':signup['username'],'password':signup['new_password']}
        signed_in = self.expect(client,'login',200,credentials)
        self.assertEqual(signed_in['role'],'family')
        self.assertEqual(self.expect(client,'profile/elders',200),[])

        recovery_code = created['recovery_code']
        with closing(sqlite3.connect(self.db)) as db:
            stored = db.execute('SELECT code_digest FROM account_recovery WHERE user_id=?',(signed_in['id'],)).fetchone()[0]
            self.assertIsInstance(stored,bytes)
            self.assertNotIn(recovery_code.encode(),stored)
        reset_client = Client(self.url)
        reset = {'username':signup['username'],'new_password':'SecondPass123!',
                 'confirm_password':'SecondPass123!','recovery_code':recovery_code}
        bad = self.expect(reset_client,'password/reset',400,{**reset,'recovery_code':'0'*32})
        self.assertEqual(self.expect(reset_client,'password/reset',400,{**reset,'username':'missing-account'}),bad)
        updated = self.expect(reset_client,'password/reset',200,reset)
        self.assertNotEqual(updated['recovery_code'],recovery_code)
        self.expect(client,'profile',401)
        self.expect(reset_client,'password/reset',400,reset)
        self.expect(reset_client,'login',401,credentials)
        self.expect(reset_client,'login',200,{**credentials,'password':reset['new_password']})

    def test_existing_account_can_generate_recovery_code(self):
        self.expect(Client(self.url),'profile/recovery',401,{'current_password':'Demo2027!'})
        self.expect(self.worker,'profile/recovery',400,{'current_password':'wrong'})
        first = self.expect(self.worker,'profile/recovery',200,{'current_password':'Demo2027!'})
        second = self.expect(self.worker,'profile/recovery',200,{'current_password':'Demo2027!'})
        client = Client(self.url)
        values = {'username':'worker','new_password':'Different123!','confirm_password':'Different123!'}
        self.expect(client,'password/reset',400,{**values,**first})
        self.expect(client,'password/reset',200,{**values,**second})
        self.expect(self.worker,'profile',401)
        self.assertEqual(self.expect(client,'login',200,{'username':'worker','password':'Different123!'})['role'],'worker')

    def test_custom_service_is_scoped_and_displays_order_name(self):
        services = {s['name']:s for s in self.expect(self.resident,'catalog',200)['services']}
        self.assertFalse(services['上门阅读陪伴']['custom'])
        self.assertFalse(services['日常用品收纳']['custom'])
        other = services['其它']
        self.assertTrue(other['custom'])
        fields = {'elder_id':1,'service_id':other['id'],'slot':self.slot}
        self.expect(self.resident,'orders',400,fields)
        for note in ('',' \t '):
            error = self.expect(self.resident,'orders',400,{
                **fields,'custom_service_name':'整理家庭相册','note':note
            })
            self.assertIn('请填写备注',error['error'])
        custom = self.expect(self.resident,'orders',201,{
            **fields,'custom_service_name':'整理家庭相册','custom_service_detail':'按年份归整相册','note':'请提前联系'
        })
        oid = custom['id']
        self.assertEqual((custom['service_name'],custom['custom_service_detail']),('整理家庭相册','按年份归整相册'))
        indexed = self.expect(self.admin,'orders?'+urlencode({'keyword':'家庭相册','service_id':other['id']}),200)
        self.assertEqual([(order['id'],order['service_name']) for order in indexed['orders']],[(oid,'整理家庭相册')])
        inbox = self.expect(self.admin,f'support/orders?order_id={oid}',200)
        self.assertEqual(inbox['threads'][0]['service_name'],'整理家庭相册')
        self.expect(self.login('resident2'),f'orders/{oid}',404)
        self.step(self.admin,oid,'approve','approved')
        self.assertEqual(self.step(self.admin,oid,'assign','assigned',{'worker_id':3})['service_name'],'整理家庭相册')
        self.assertEqual(self.expect(self.worker,f'orders/{oid}',200)['custom_service_detail'],'按年份归整相册')

    def chat(self, client, order_id, thread='', status=200, data=None, query=''):
        path = f'orders/{order_id}/chat'+('/'+thread if thread else '')+query
        return self.expect(client,path,status,data)

    def message(self, client, order_id, thread, body, status=201, request_id=None):
        return self.chat(client,order_id,thread,status,{'body':body,'request_id':request_id or uuid4().hex})

    def test_order_chat_roles_and_unread(self):
        oid = self.create()
        other = self.login('resident2')
        self.assertEqual([c['key'] for c in self.chat(self.resident,oid)['channels']],['community'])
        self.chat(other,oid,'community',404)
        self.chat(Client(self.url),oid,status=401)
        request_id = uuid4().hex
        first = self.message(self.resident,oid,'community','可以提前半小时联系吗？',request_id=request_id)
        retry = self.message(self.resident,oid,'community','可以提前半小时联系吗？',request_id=request_id)
        self.assertEqual(first['id'],retry['id'])
        queue = self.expect(self.admin,'orders',200)['orders']
        self.assertEqual(next(o for o in queue if o['id']==oid)['unread_messages'],1)
        inbox = self.chat(self.admin,oid,'community')['messages']
        self.assertEqual([m['body'] for m in inbox],['可以提前半小时联系吗？'])
        self.assertFalse(inbox[0]['mine'])
        self.chat(self.admin,oid,'community/read',data={'last_id':first['id']})
        self.assertEqual(self.chat(self.admin,oid)['channels'][0]['unread'],0)

        self.step(self.admin,oid,'approve','approved')
        self.step(self.admin,oid,'assign','assigned',{'worker_id':3})
        self.message(self.admin,oid,'dispatch-3','上门前请核对预约')
        self.chat(self.worker,oid,'community',404)
        self.chat(self.resident,oid,'dispatch-3',404)
        self.chat(self.resident,oid,'visit-3',404)
        self.assertEqual(self.chat(self.worker,oid,'dispatch-3')['messages'][0]['body'],'上门前请核对预约')
        self.message(self.worker,oid,'dispatch-3','收到安排')
        self.step(self.worker,oid,'accept','accepted')
        last=self.message(self.worker,oid,'visit-3','我会提前联系')
        self.assertEqual(self.chat(self.resident,oid,'visit-3',query='?after=0')['messages'][0]['id'],last['id'])
        self.chat(self.admin,oid,'visit-3',404)
        self.chat(self.resident,oid,'community/read',400,{'last_id':last['id']})
        self.chat(self.resident,oid,'visit-3/read',data={'last_id':last['id']})
        self.assertEqual(self.chat(self.resident,oid)['channels'][-1]['unread'],0)
        self.message(self.resident,oid,'visit-3',' ',400)
        self.message(self.resident,oid,'visit-3','x'*1001,400)

    def test_order_chat_reassignment_isolates_threads(self):
        oid = self.create()
        self.step(self.admin,oid,'approve','approved')
        self.step(self.admin,oid,'assign','assigned',{'worker_id':3})
        self.message(self.admin,oid,'dispatch-3','旧安排')
        self.step(self.worker,oid,'decline',None,{'note':'临时请假'})
        self.chat(self.worker,oid,'dispatch-3',404)
        self.step(self.admin,oid,'assign','assigned',{'worker_id':4})
        self.chat(self.admin,oid,'dispatch-3',404)
        self.message(self.admin,oid,'dispatch-3','未发送的旧草稿',404)
        worker2=self.login('worker2')
        self.chat(worker2,oid,'dispatch-3',404)
        self.assertEqual(self.chat(worker2,oid,'dispatch-4')['messages'],[])
        self.message(self.admin,oid,'dispatch-4','新安排')
        self.assertEqual(self.chat(worker2,oid,'dispatch-4')['messages'][0]['body'],'新安排')
        self.chat(self.resident,oid,'visit-4',404)
        self.step(worker2,oid,'accept','accepted')
        self.message(self.resident,oid,'visit-4','好的')
        self.chat(self.worker,oid,'visit-4',404)

    def test_visit_image_is_scoped_and_retry_safe(self):
        encoded = (
            '/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nIC'
            'IsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIy'
            'MjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAADAAQDASIAAhEBAxEB/8QAFQABAQAAAAAAAAAAAA'
            'AAAAAAAAL/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/8QAFQEBAQAAAAAAAAAAAAAAAAAABAb/xAAUEQEAAAAAAAAA'
            'AAAAAAAAAAAA/9oADAMBAAIRAxEAPwCQAke//9k='
        )
        oid = self.create()
        self.step(self.admin,oid,'approve','approved')
        self.step(self.admin,oid,'assign','assigned',{'worker_id':3})
        self.step(self.worker,oid,'accept','accepted')
        payload = {'body':'','request_id':uuid4().hex,'image':encoded}
        self.chat(self.resident,oid,'visit-3',400,{**payload,'image':'invalid'})
        first = self.chat(self.resident,oid,'visit-3',201,payload)
        self.assertEqual(first,self.chat(self.resident,oid,'visit-3',201,payload))
        self.assertEqual(first['body'],'')
        self.assertEqual(first['image'],{'width':4,'height':3})
        self.assertEqual(len(self.chat(self.worker,oid,'visit-3')['messages']),1)
        path = f'orders/{oid}/chat/visit-3/image/{first["id"]}'
        self.assertEqual(self.worker.request(path),(200,base64.b64decode(encoded)))
        self.assertEqual(self.admin.request(path)[0],404)
        self.assertEqual(self.login('resident2').request(path)[0],404)
        self.assertEqual(self.worker.request(f'orders/4/chat/visit-3/image/{first["id"]}')[0],404)
        self.assertEqual(self.expect(self.resident,'inbox',200)['threads'][0]['preview'],'[图片]')

    def test_order_chat_history_pages(self):
        oid=self.create()
        recorded=[self.message(self.resident,oid,'community',str(n))['id'] for n in range(42)]
        latest=self.chat(self.admin,oid,'community')
        self.assertTrue(latest['more'])
        self.assertEqual([m['id'] for m in latest['messages']],recorded[-10:])
        batch = latest
        collected = [m['id'] for m in batch['messages']]
        while batch['more']:
            batch = self.chat(self.admin,oid,'community',query='?before='+str(collected[0]))
            self.assertLessEqual(len(batch['messages']),10)
            collected = [m['id'] for m in batch['messages']] + collected
        self.assertEqual(collected,recorded)
        oldest=self.chat(self.admin,oid,'community',query='?before='+str(recorded[2]))
        self.assertEqual([m['id'] for m in oldest['messages']],recorded[:2])
        self.assertFalse(oldest['more'])
        self.chat(self.admin,oid,'community',400,query='?before=42&after=1')

    def test_workspace_and_history_keep_role_scope(self):
        own = self.create()
        dashboard = self.expect(self.resident,'workspace',200)
        self.assertIn(own,[row['id'] for row in dashboard['queue']])
        self.assertNotIn(5,[row['id'] for row in dashboard['queue']])
        active = self.expect(self.resident,'orders?bucket=active',200)
        self.assertEqual({row['id'] for row in active['orders']},{own,1,2,3})
        history = self.expect(self.resident,'orders?bucket=history&keyword=yl-0004&outcome=completed',200)
        self.assertEqual([row['id'] for row in history['orders']],[4])
        self.assertEqual(self.expect(self.login('resident2'),'orders?bucket=history&keyword=YL-0004',200)['total'],0)
        self.expect(self.resident,'orders?bucket=unknown',400)
        self.expect(self.resident,'schedule',403)
        seed = self.expect(self.admin,'orders/3',200)
        day = seed['slot'][:10]
        schedule = self.expect(self.worker,'schedule?day='+day,200)
        self.assertEqual([row['id'] for row in schedule['orders']],[3])
        filtered = self.expect(self.admin,'schedule?day='+day+'&worker_id=4',200)
        self.assertNotIn(3,[row['id'] for row in filtered['orders']])

    def test_reschedule_respects_state_and_rolls_back_conflict(self):
        first = self.create()
        another_day = (datetime.fromisoformat(self.slot)+timedelta(days=1)).strftime('%Y-%m-%dT%H:%M')
        moved = self.step(self.resident,first,'reschedule','pending',{'slot':another_day,'note':'调整到次日'})
        self.assertEqual(moved['slot'],another_day)
        self.assertEqual(moved['events'][0]['action'],'reschedule')
        self.step(self.admin,first,'approve','approved')
        self.step(self.admin,first,'assign','assigned',{'worker_id':3})
        self.expect(self.resident,f'orders/{first}/reschedule',409,{'slot':self.slot,'note':'修改'})
        self.expect(self.worker,f'orders/{first}/reschedule',403,{'slot':self.slot,'note':'修改'})
        second = self.create(elder=3)
        self.step(self.admin,second,'approve','approved')
        self.step(self.admin,second,'assign','assigned',{'worker_id':3})
        self.expect(self.admin,f'orders/{first}/reschedule',409,{'slot':self.slot,'note':'发生冲突'})
        self.assertEqual(self.expect(self.admin,f'orders/{first}',200)['slot'],another_day)
        self.step(self.worker,first,'accept','accepted')
        self.expect(self.admin,f'orders/{first}/reschedule',409,{'slot':self.slot,'note':'已接单'})

    def test_conversation_center_search_unread_and_roles(self):
        oid = self.create()
        inbox = f'inbox?order_id={oid}'
        support = f'support/orders?order_id={oid}'
        other = self.login('resident2')
        self.assertEqual(self.expect(self.resident,inbox,200)['total'],0)
        self.assertEqual([row['thread_key'] for row in self.expect(self.resident,support,200)['threads']],['community'])
        self.assertEqual(self.expect(other,support,200)['total'],0)
        first = self.message(self.resident,oid,'community','跟进请求')
        items = self.expect(self.admin,support+'&unread=1',200)
        self.assertEqual(items['threads'][0]['preview'],'跟进请求')
        self.chat(self.admin,oid,'community/read',data={'last_id':first['id']})
        self.assertEqual(self.expect(self.admin,support+'&unread=1',200)['total'],0)
        self.step(self.admin,oid,'approve','approved')
        self.step(self.admin,oid,'assign','assigned',{'worker_id':3})
        self.assertEqual(self.expect(self.worker,inbox,200)['total'],0)
        self.assertEqual([row['thread_key'] for row in self.expect(self.worker,support,200)['threads']],['dispatch-3'])
        self.step(self.worker,oid,'accept','accepted')
        for client in (self.resident,self.worker):
            self.assertEqual([row['thread_key'] for row in self.expect(client,inbox,200)['threads']],['visit-3'])
        self.assertEqual(self.expect(other,inbox,200)['total'],0)
        self.assertEqual(self.expect(self.admin,inbox,200)['total'],0)
        self.assertEqual({row['thread_key'] for row in self.expect(self.admin,support,200)['threads']},
                         {'dispatch-3','community'})

    def test_general_support_can_start_without_order(self):
        route = 'support/1/chat/general'
        other = self.login('resident2')
        self.expect(other,route,404)
        self.expect(self.worker,route,404)
        self.assertEqual(self.expect(self.resident,'support/1/chat',200)['channels'][0]['key'],'general')
        self.assertEqual(self.expect(self.admin,'support/accounts',200),[])
        payload = {'body':'想了解上门事务咨询', 'request_id':uuid4().hex}
        first = self.expect(self.resident,route,201,payload)
        self.assertEqual(self.expect(self.resident,route,201,payload)['id'],first['id'])
        self.assertEqual(self.expect(self.admin,'support/accounts',200)[0]['unread'],1)
        self.expect(self.admin,route+'/read',200,{'last_id':first['id']})
        self.assertEqual(self.expect(self.admin,'support/accounts',200)[0]['unread'],0)
        self.expect(self.admin,route,201,{'body':'您好，可以在预约服务里选上门事务咨询。','request_id':uuid4().hex})
        messages = self.expect(self.resident,route,200)['messages']
        self.assertEqual([row['mine'] for row in messages],[True,False])
        self.assertEqual(len(messages),2)

    def test_elder_profiles_are_scoped_to_linked_resident(self):
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("INSERT INTO elder_profiles VALUES(1,'陈秀兰','女',72,'000-0000-0001')")
            db.execute("""
                INSERT INTO elder_profile_details(elder_id,identity_number,health_status)
                VALUES(1,'DEMO-0001','可独立步行')
            """)
            db.commit()
        elders = self.expect(self.resident,'profile/elders',200)
        self.assertEqual({elder['id'] for elder in elders},{1,3})
        self.assertEqual(elders[0]['full_name'],'陈秀兰')
        self.assertEqual(elders[0]['relationship'],'家属')
        self.assertIsNone(elders[1]['age'])
        self.assertNotIn('identity_number',elders[0])
        details = self.expect(self.resident,'profile/elders/1',200)
        self.assertEqual((details['identity_number'],details['health_status']),('DEMO-0001','可独立步行'))
        self.assertIsNone(self.expect(self.resident,'profile/elders/3',200)['identity_number'])
        other = self.login('resident2')
        self.assertEqual([elder['id'] for elder in self.expect(other,'profile/elders',200)],[2])
        self.expect(other,'profile/elders/1',404)
        for account in (self.admin,self.worker):
            self.expect(account,'profile/elders',403)
            self.expect(account,'profile/elders/1',403)

    def test_create_and_edit_authorized_elder(self):
        fields = {'full_name':'李明','relationship':'父亲','address':'长青社区演示地址',
                  'gender':'男','age':71,'phone':'000-0000-0011','identity_number':'DEMO-0011',
                  'health_status':'独立行动','notes':'测试档案'}
        self.expect(self.resident,'profile/elders',400,{**fields,'address':''})
        self.expect(self.worker,'profile/elders',403,fields)
        profile = self.expect(self.resident,'profile',200)
        self.expect(self.resident,'profile',200,{**profile,**fixture_identity()})
        self.expect(self.admin,'admin/identity/verify',200,{'user_id':profile['id'],'approved':True})
        oid = self.expect(self.resident,'profile/elders',201,{**fields,'consent_evidence':fixture_signature()})['id']
        self.expect(self.admin,'admin/consents/verify',200,{'family_user_id':profile['id'],'elder_id':oid,'reviewed':True})
        path = f'profile/elders/{oid}'
        self.assertNotIn(oid,{elder['id'] for elder in self.expect(self.login('resident2'),'profile/elders',200)})
        self.expect(self.login('resident2'),path,404,{**fields,'address':'另一社区'})
        self.expect(self.resident,path,400,{**fields,'age':151})
        self.expect(self.resident,path,200,{**fields,'name':'李叔叔','relationship':'爷爷','age':72,'notes':''})
        profile = next(elder for elder in self.expect(self.resident,'profile/elders',200) if elder['id']==oid)
        self.assertEqual((profile['full_name'],profile['name'],profile['relationship'],profile['age']),
                         ('李明','李叔叔','爷爷',72))
        details = self.expect(self.resident,path,200)
        self.assertEqual((details['identity_number'],details['health_status'],details['notes']),
                         ('DEMO-0011','独立行动',''))
        self.create(elder=oid)

    def test_removing_elder_keeps_other_links_and_existing_orders(self):
        profile = 'profile/elders/1'
        remove = profile+'/remove'
        other = self.login('resident2')
        self.expect(self.resident,remove,405)
        self.expect(self.worker,remove,403,{})
        self.expect(other,remove,404,{})
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("INSERT INTO elder_access(user_id,elder_id,relationship) VALUES(5,1,'家属')")
            db.execute("INSERT INTO elder_profiles(elder_id,full_name) VALUES(1,'陈秀兰')")
            db.commit()
        self.expect(self.resident,remove,200,{})
        self.expect(self.resident,remove,404,{})
        self.expect(self.resident,profile,404)
        self.expect(self.resident,profile,404,{'full_name':'禁止修改'})
        self.assertNotIn(1,{item['id'] for item in self.expect(self.resident,'profile/elders',200)})
        self.assertIn(1,{item['id'] for item in self.expect(other,'profile/elders',200)})
        self.expect(other,profile,200)
        self.assertEqual(self.expect(self.resident,'orders/1',200)['status'],'pending')
        self.assertEqual(self.expect(self.resident,'orders/4',200)['status'],'closed')
        self.expect(self.resident,'orders',403,{'elder_id':1,'service_id':1,'slot':self.slot})
        matched = self.expect(self.resident,'orders?'+urlencode({'keyword':'陈秀兰'}),200)
        self.assertEqual({row['id'] for row in matched['orders']},{1,3,4})
        self.assertTrue(all(row['elder_full_name']=='陈秀兰' for row in matched['orders']))
        own_orders = self.expect(self.resident,'orders',200)['orders']
        self.assertIsNone(next(row for row in own_orders if row['id']==2)['elder_full_name'])
        # v2 explicitly permits authorized family members to view the linked elder’s orders.
        self.assertEqual(self.expect(other,'orders?'+urlencode({'keyword':'陈秀兰'}),200)['total'],3)
        worker_order = next(row for row in self.expect(self.worker,'orders',200)['orders'] if row['id']==4)
        self.assertNotIn('elder_full_name',worker_order)

    def test_support_images_follow_conversation_permissions(self):
        source = (Path(__file__).resolve().parents[1]/'demo_media'/'lamp.jpg').read_bytes()
        image = base64.b64encode(source).decode('ascii')
        payload = {'body':'灯具照片 😊', 'request_id':uuid4().hex, 'image':image}
        general = 'support/1/chat/general'
        sent = self.expect(self.resident,general,201,payload)
        self.assertEqual(sent,self.expect(self.resident,general,201,payload))
        self.assertIn('image',sent)
        image_path = f'{general}/image/{sent["id"]}'
        self.assertEqual(self.admin.request(image_path),(200,source))
        self.assertEqual(self.login('resident2').request(image_path)[0],404)
        self.assertEqual(self.worker.request(image_path)[0],404)
        self.assertEqual(self.expect(self.admin,'support/accounts',200)[0]['preview'],'灯具照片 😊')

        oid = self.create()
        community = f'orders/{oid}/chat/community'
        sent = self.expect(self.admin,community,201,{**payload,'request_id':uuid4().hex})
        image_path = f'{community}/image/{sent["id"]}'
        self.assertEqual(self.resident.request(image_path),(200,source))
        self.assertEqual(self.worker.request(image_path)[0],404)

    def test_new_services_and_resident_order_page_size(self):
        services = self.expect(self.resident,'catalog',200)['services']
        self.assertEqual(len(services),18)
        consultation = next(item for item in services if item['name']=='上门事务咨询')
        for offset in range(17):
            slot = (datetime.now(LOCAL_TIME)+timedelta(days=8+offset)).replace(hour=11, minute=0)
            self.expect(self.resident,'orders',201,{'elder_id':1, 'service_id':consultation['id'],
                'slot':slot.strftime('%Y-%m-%dT%H:%M')})
        for scope in ('', '&bucket=active', '&status=pending'):
            with self.subTest(scope=scope):
                query = 'orders?service_id='+str(consultation['id'])+scope
                first = self.expect(self.resident,query,200)
                second = self.expect(self.resident,query+'&page=2',200)
                self.assertEqual((first['page_size'],len(first['orders']),len(second['orders'])),(10,10,7))
                self.assertEqual(first['total'],17)
                self.assertTrue({o['id'] for o in first['orders']}.isdisjoint(o['id'] for o in second['orders']))
                self.assertEqual(self.expect(self.admin,query,200)['page_size'],10)

if __name__ == '__main__':
    unittest.main(verbosity=2)
