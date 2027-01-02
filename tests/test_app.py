"""End-to-end automated tests for Home Eldercare Management v2 (4-role + Package B)."""
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from http.cookiejar import CookieJar
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener

from backend import app
from scripts.populate_chat import populate_support_chats, populate_visit_chats
from scripts.populate_orders import populate, populate_new_services


def future_slot(days=5, hour=10):
    dt = datetime.now(app.LOCAL_TIME) + timedelta(days=days)
    return dt.strftime('%Y-%m-%d') + f'T{hour:02d}:00'


def signup_identity(age):
    today=datetime.now(app.LOCAL_TIME).date()
    return {'role':'user','age':age,'birth_date':f'{today.year-age:04}-01-01'}


def fixture_identity():
    digits = '99999919800101001'
    check = '10X98765432'[sum(int(v)*w for v,w in zip(digits,(7,9,10,5,8,4,2,1,6,3,7,9,10,5,8,4,2)))%11]
    return {'identity_number':digits+check,'residence':'测试社区虚构地址 1 号','marital_status':'不便透露'}

def fixture_signature():
    import struct,zlib
    def chunk(tag,data):
        return struct.pack('>I',len(data))+tag+data+struct.pack('>I',zlib.crc32(tag+data)&0xffffffff)
    width,height=32,16
    pixels=b''.join(b'\x00'+bytes(0 if x==y or x==y+5 else 255 for x in range(width)) for y in range(height))
    png=b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',width,height,8,0,0,0,0))+chunk(b'IDAT',zlib.compress(pixels))+chunk(b'IEND',b'')
    return {'kind':'signature','mime':'image/png','data':base64.b64encode(png).decode('ascii')}


class Client:
    def __init__(self, base):
        self.base = base
        self.opener = build_opener(HTTPCookieProcessor(CookieJar()))

    def req(self, path, payload=None, method=None, headers=None):
        data = json.dumps(payload).encode('utf-8') if payload is not None else None
        req_headers = {'Content-Type': 'application/json'} if data is not None else {}
        if headers:
            req_headers.update(headers)
        req = Request(self.base + path, data=data, headers=req_headers, method=method or ('POST' if data is not None else 'GET'))
        try:
            with self.opener.open(req) as resp:
                raw = resp.read()
                ctype = resp.headers.get('Content-Type', '')
                return resp.status, (json.loads(raw) if 'application/json' in ctype else raw)
        except HTTPError as err:
            raw = err.read()
            try:
                body = json.loads(raw)
            except Exception:
                body = raw
            return err.code, body

    def login(self, username, password='Demo2027!'):
        return self.req('/api/login', {'username': username, 'password': password})


class V2WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / 'test_v2.sqlite3'
        app.initialize(self.db_path)
        self.server = app.ServiceServer(('127.0.0.1', 0), self.db_path)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f'http://127.0.0.1:{self.server.server_port}'

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def client(self, username=None):
        c = Client(self.base)
        if username:
            status, _ = c.login(username)
            self.assertEqual(status, 200)
        return c

    def test_assistant_scopes_records_and_mobile_rejects_admin_login(self):
        elder, family = self.client('elder'), self.client('family2')
        mobile = self.client()
        self.assertEqual(mobile.req('/api/assistant', {'question': '我的预约'})[0], 401)
        self.assertEqual(mobile.req('/api/login', {
            'username': 'admin', 'password': 'Demo2027!', 'client': 'android',
        })[0], 403)
        self.assertEqual(mobile.req('/api/login', {
            'username': 'worker', 'password': 'Demo2027!', 'client': 'android',
        })[0], 200)
        status, order = elder.req('/api/orders', {'service_id': 2, 'slot': future_slot(16, 9)})
        self.assertEqual(status, 201)
        question = f"查一下 YL-{order['id']:04d}"
        status, answer = elder.req('/api/assistant', {'question': question})
        self.assertEqual(status, 200)
        self.assertEqual([record['id'] for record in answer['records']], [order['id']])
        self.assertFalse({'address', 'visit_code', 'elder_name'} & answer['records'][0].keys())
        self.assertEqual(family.req('/api/assistant', {'question': question})[1]['records'], [])
        self.assertEqual(mobile.req('/api/assistant', {'question': '看建议', 'previous': 'complaints'})[1]['intent'], 'orders')

    def test_team_dispatch_claim_fallback_attendance_and_signatures(self):
        with app.database(self.db_path, write=True) as db:
            db.execute("""INSERT INTO users(username,name,role,salt,password_hash)
                SELECT 'admin2','值班管理员',role,salt,password_hash FROM users WHERE username='admin'""")
        admin, second = self.client('admin'), self.client('admin2')
        elder, family = self.client('elder'), self.client('family')
        worker, worker2 = self.client('worker'), self.client('worker2')
        for path in ('/api/team/chat', '/api/admin/attendance', '/api/admin/activity'):
            self.assertEqual(family.req(path)[0], 403)
        group = worker.req('/api/team/chat')[1]
        self.assertEqual(group['participants'], 4)
        self.assertEqual({member['role'] for member in group['members']}, {'admin', 'worker'})
        self.assertTrue(all(set(member) == {'id','name','role'} for member in group['members']))
        self.assertEqual(second.req('/api/team/chat', {'body': '请留意今天的群内接单'})[0], 201)
        self.assertEqual(worker.req('/api/team/chat')[1]['messages'][0]['sender_name'], '值班管理员')

        def offer(days):
            status, order = elder.req('/api/orders', {'service_id': 2, 'slot': future_slot(days)})
            self.assertEqual(status, 201, order)
            oid = order['id']
            self.assertEqual(admin.req(f'/api/orders/{oid}/approve', {})[0], 200)
            status, post = admin.req('/api/team/share', {'order_id': oid})
            self.assertEqual(status, 201, post)
            return {'order_id': oid, 'dispatch_id': post['id']}

        first = offer(9)
        oid = first['order_id']
        self.assertEqual(worker.req('/api/workspace')[1]['dispatch_unread'], 1)
        self.assertEqual(worker.req('/api/team/read', {'through': first['dispatch_id']})[0], 200)
        self.assertEqual(worker.req('/api/workspace')[1]['dispatch_unread'], 0)
        self.assertEqual(worker2.req('/api/workspace')[1]['dispatch_unread'], 1)
        self.assertEqual(admin.req('/api/team/share', {'order_id': oid})[0], 409)
        self.assertEqual(second.req(f'/api/orders/{oid}/assign', {'worker_id': 3})[0], 409)
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(lambda client: client.req('/api/team/claim', first), (worker, worker2)))
        self.assertEqual(sorted(status for status, _ in replies), [200, 409], replies)
        claimed = next(item for status, item in replies if status == 200)
        self.assertEqual(claimed['status'], 'accepted')
        self.assertTrue(claimed['visit_code'])
        card = next(item for item in worker.req('/api/team/chat')[1]['messages'] if item['order_id'] == oid)
        self.assertEqual(card['state'], 'claimed')
        self.assertFalse({'address', 'elder_name', 'visit_code'} & card.keys())

        later, sooner = offer(12), offer(10)
        with app.database(self.db_path, write=True) as db:
            db.execute("UPDATE team_dispatch_posts SET deadline_at='2000-01-01T00:00:00Z' WHERE id IN (?,?)",
                       (later['dispatch_id'], sooner['dispatch_id']))
        queue = second.req('/api/team/chat')[1]['queue']
        self.assertEqual([row['order_id'] for row in queue], [sooner['order_id'], later['order_id']])
        self.assertEqual(second.req('/api/team/manual-queue')[1]['orders'], queue)
        self.assertEqual(worker.req('/api/team/manual-queue')[0], 403)
        self.assertEqual(worker.req('/api/workspace')[1]['dispatch_unread'], 0)
        self.assertEqual(worker.req('/api/team/claim', sooner)[0], 409)
        day = future_slot(10)[:10]
        self.assertEqual(second.req('/api/admin/attendance', {'day': day, 'worker_id': 3, 'status': 'leave'})[0], 200)
        order_path = '/api/orders/' + str(sooner['order_id'])
        self.assertEqual(second.req(order_path + '/assign', {'worker_id': 3})[0], 409)
        assigned, detail = second.req(order_path + '/assign', {
            'worker_id': 4, 'force_override': True, 'note': '已协调服务人员和老人偏好',
        })
        self.assertEqual(assigned, 200, detail)
        self.assertEqual(second.req(order_path)[1]['events'][0]['actor_name'], '值班管理员')
        own = second.req('/api/admin/activity')[1]['entries']
        self.assertEqual({item['kind'] for item in own}, {'登记考勤', '人工派单'})
        self.assertTrue(all(item['actor_name'] == '值班管理员' for item in own))
        self.assertTrue(all(item['actor_name'] == '林岚' for item in admin.req('/api/admin/activity')[1]['entries']))

    def test_expired_visit_is_preserved_and_can_be_edited(self):
        elder, worker = self.client('elder'), self.client('worker')
        overdue = (datetime.now(app.LOCAL_TIME)-timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M')
        with app.database(self.db_path, write=True) as db:
            db.execute('UPDATE orders SET slot=? WHERE id=6', (overdue,))
        self.assertFalse(self.client().req('/api/public/verify?code=639412')[1]['valid'])
        status, original = elder.req('/api/orders/6')
        self.assertEqual(status, 200)
        self.assertEqual((original['status'],original['outcome'],original['visit_code']),('closed','failed',''))
        self.assertTrue(original['can_edit_unfulfilled'])
        self.assertEqual([e['action'] for e in original['events']].count('expire'),1)
        self.assertEqual(worker.req('/api/orders/6/start',{})[0],409)
        self.assertEqual(elder.req('/api/orders?status=unfulfilled')[1]['total'],1)
        self.assertEqual(elder.req('/api/complaints',dict(order_id=6,content='无人到场',category=app.COMPLAINT_CATEGORIES[0]))[0],201)
        payload=dict(edit=True,service_id=1,slot=future_slot(),note='变更服务项目及时间')
        status, replacement = elder.req('/api/orders/6/reopen',payload)
        self.assertEqual(status,201,replacement)
        self.assertEqual(replacement['parent_order_id'],6)
        self.assertEqual(replacement['status'],'pending')
        self.assertEqual(replacement['service_id'],1)
        self.assertEqual(elder.req('/api/orders/6')[1]['outcome'],'failed')
        self.assertEqual(elder.req('/api/orders/6/reopen',payload)[0],409)

    def test_worker_registration_and_reject_age_mismatch(self):
        anonymous = self.client()
        signup = dict(name='新用户',username='worker_new',new_password='Password123!',confirm_password='Password123!')
        self.assertEqual(anonymous.req('/api/register',{**signup,**signup_identity(61),'age':60})[0],400)
        self.assertEqual(anonymous.req('/api/register',{**signup,'role':'worker'})[1]['role'],'worker')
        self.assertEqual(anonymous.login('worker_new','Password123!')[0],200)
        self.assertEqual(anonymous.req('/api/orders')[1]['total'],0)

    def test_desktop_booking_rules_and_privacy(self):
        family, elder = self.client('family'), self.client('elder')
        admin, worker = self.client('admin'), self.client('worker')
        self.assertEqual(admin.req('/api/orders/2')[1]['deliverables'][-1]['title'],'告知社区活动')
        self.assertTrue(family.req('/api/care/availability?elder=3&service=3&day='+future_slot()[:10])[1]['warnings']['14:00'])
        self.assertEqual(admin.req('/api/orders/2/assign',{'worker_id':3})[0],409)
        self.assertEqual(admin.req('/api/orders/2/assign',{'worker_id':3,'force_override':True,'note':'本人确认'})[0],200)
        admin.req('/api/orders/5/approve',{})
        self.assertEqual(admin.req('/api/orders/5/assign',{'worker_id':3,'force_override':True,'note':'不匹配'})[0],409)
        self.assertEqual(worker.req('/api/care/report')[0],403)
        month=future_slot(2)[:7]
        data=dict(id=1,month=month,status='符合')
        self.assertEqual(elder.req('/api/care/subsidy',data)[0],403)
        self.assertEqual(admin.req('/api/care/subsidy',data)[0],200)
        bills=elder.req('/api/care/report?month='+month)[1]['bills']
        self.assertEqual(next(b for b in bills if b['id']==1)['net'], 0)
        self.assertEqual(elder.req('/api/care/availability?elder=2&service=3&day='+future_slot()[:10])[0],403)
        worker.req('/api/orders/6')
        self.assertTrue(any(r['actor']==3 for r in elder.req('/api/care/audit')[1]))
        self.assertEqual(worker.req('/api/care/audit')[0],403)
        self.assertEqual(admin.req('/api/care/report')[0],200)
        self.assertEqual(elder.req('/api/workspace')[1]['visits'][0]['id'],6)
        self.assertEqual(elder.req('/api/orders/6/arrival',{'visit_code':'639412'})[0],200)
        self.assertEqual(elder.req('/api/orders/6/arrival',{'visit_code':'639412'})[0],409)
        self.assertEqual(elder.req('/api/orders/6/elder_decline',{'note':'改天'})[0],200)
        self.assertIsNone(elder.req('/api/orders/6')[1]['arrival'])

    def test_community_intake_and_followup(self):
        admin, elder, worker = self.client('admin'), self.client('elder'), self.client('worker')
        payload = dict(full_name='示例',nickname='示例老人',address='示例楼',zone='示例片区',phone='12345678901')
        self.assertEqual(worker.req('/api/care/quick',payload)[0],403)
        st,new = admin.req('/api/care/quick',payload)
        self.assertEqual(st,200,new)
        self.assertEqual(admin.req('/api/care/quick',payload)[0],409)
        self.assertEqual(admin.req('/api/orders',dict(elder_id=new['id'],service_id=1,slot=future_slot()))[0],201)
        data = dict(category=app.COMPLAINT_CATEGORIES[0],content='回访测试',order_id=5)
        self.assertEqual(elder.req('/api/complaints',data)[0],404)
        self.assertEqual(elder.req('/api/complaints', {**data, 'order_id': 6})[0], 400)
        self.assertNotIn(6, [o['id'] for o in elder.req('/api/complaints/eligible-orders')[1]['orders']])
        with app.database(self.db_path, write=True) as db:
            db.execute("UPDATE orders SET status='closed' WHERE id=6")
        self.assertIn(6, [o['id'] for o in elder.req('/api/complaints/eligible-orders')[1]['orders']])
        cid = elder.req('/api/complaints',{**data,'order_id':6})[1]['id']
        path = '/api/complaints/'+str(cid)
        update = dict(status='resolved',handler_name='周敏',resolution_note='已回访')
        self.assertEqual(admin.req(path,update)[0],409)
        self.assertEqual(admin.req(path,{**update,'handler_name':'林岚'})[0],200)
        self.assertEqual(elder.req('/api/care/reply',dict(id=cid,answer='需要再次回访'))[0],200)
        self.assertEqual(admin.req('/api/complaints?status=investigating')[1]['total'],1)

    def test_purchase_cards_and_reassessment(self):
        worker,elder,family = self.client('worker'),self.client('elder'),self.client('family')
        path='/api/orders/6/card'
        card=dict(kind='代买预估',cents=2060,description='测试')
        self.assertEqual(worker.req(path,card)[0],200)
        receipt=base64.b64encode((app.BASE/'demo_media'/'lamp.jpg').read_bytes()).decode()
        actual={**card,'kind':'代买小票','receipt':receipt,'cents':2020}
        self.assertEqual(worker.req(path,actual)[0],409)
        self.assertEqual(elder.req(path,{'card_id':1})[0],200)
        self.assertEqual(worker.req(path,actual)[0],200)
        self.assertEqual(family.req('/api/orders/6?receipt=2')[1]['image'],receipt)
        self.assertEqual(family.req(path,{'card_id':2})[0],200)
        self.assertEqual(elder.req(path,{'card_id':2})[0],409)
        self.assertEqual(worker.req(path,{**card,'kind':'现场加项'})[0],200)
        self.assertEqual(elder.req(path,{'card_id':3,'dispute':True})[0],200)
        self.assertEqual(elder.req(path,{'card_id':3})[0],409)
        with app.database(self.db_path,write=True) as db:
            for oid in (4,6):
                app.ops.record_observation(db,oid,{'flags':['居家隐患']})
        self.assertEqual(len(family.req('/api/care/alerts')[1]),1)
        self.assertEqual(self.client('family2').req('/api/care/alerts')[1],[])
        self.assertEqual(self.client('admin').req('/api/care/follow',dict(id=6,note='已回访'))[0],200)
        self.assertEqual(family.req('/api/care/alerts')[1][0]['recent'][0]['followup'],'已回访')

    def test_plan_exception_and_repeat_booking(self):
        elder=self.client('elder')
        today=datetime.now(app.LOCAL_TIME)
        plan=elder.req('/api/plans')[1]['plans'][0]
        day=next(future_slot(i,11) for i in range(1,8) if str((today+timedelta(days=i)).isoweekday()) in plan['weekdays'])
        self.assertEqual(elder.req('/api/care/change',dict(id=1,original=day,replacement=''))[0],200)
        self.assertNotIn(day,[x['slot'] for x in elder.req('/api/plans/1/generate',{})[1]['created']])
        for hour in (8,9):
            self.assertEqual(elder.req('/api/orders',dict(service_id=15,slot=future_slot(17,hour)))[0],201)
        self.assertEqual(elder.req('/api/orders',dict(service_id=15,slot=future_slot(17,10)))[0],201)

    def test_elder_adds_multiple_delegates_without_overwriting_permissions(self):
        anonymous = self.client()
        pwd = 'TestPass123!'
        self.assertEqual(anonymous.req('/api/register', {
            **signup_identity(72),'username':'elder_test29','name':'测试老人','address':'虚构地址',
            'new_password':pwd,'confirm_password':pwd})[0],201)
        elder = self.client()
        self.assertEqual(elder.login('elder_test29',pwd)[0],200)
        eid = elder.req('/api/session')[1]['elder_id']
        url = '/api/elder/consents'
        booking = dict(family_username='resident',relationship='邻居',can_book=True,can_view_health=False)
        health = dict(family_username='resident2',relationship='朋友的女儿',can_book=False,can_view_health=True)
        self.assertEqual(anonymous.req(url,booking)[0],401)
        for role in ('family','admin','worker'):
            self.assertEqual(self.client(role).req(url,booking)[0],403)
        for name in ('elder','worker2','admin','fam%','no_such_user',''):
            code = elder.req(url,{**booking,'family_username':name})[0]
            self.assertEqual(code,404 if name else 400)
        for bad in ({'can_view_health':'false'}, {'can_book':1}, {'can_book':None},
                    {'can_book':False}, {'relationship':''}):
            self.assertEqual(elder.req(url,{**booking,**bad})[0],400)
        self.assertEqual(elder.req(url,{k:v for k,v in booking.items() if k!='can_view_health'})[0],400)
        self.assertEqual(elder.req(url)[1]['consents'],[])

        for count, payload in enumerate((booking,health),1):
            code,data=elder.req(url,payload)
            self.assertEqual(code,201)
            self.assertEqual(set(data),{'elder','consents','visit_brief'})
            self.assertEqual(data['elder']['id'],eid)
            self.assertEqual(len(data['consents']),count)
        rows={r['username']:r for r in data['consents']}
        self.assertEqual((rows['family']['relationship'],rows['family']['can_book'],rows['family']['can_view_health']),('邻居',1,0))
        self.assertEqual((rows['family2']['relationship'],rows['family2']['can_book'],rows['family2']['can_view_health']),('朋友的女儿',0,1))
        self.assertEqual(elder.req(url,{**health,'family_username':'family'})[0],409)
        self.assertEqual(elder.req(url)[1]['consents'],data['consents'])
        order={'elder_id':eid,'service_id':1,'slot':future_slot(8,12)}
        self.assertEqual(self.client('family').req('/api/orders',order)[0],201)
        self.assertEqual(self.client('family2').req('/api/orders',order)[0],403)
        self.assertIn('未开放',self.client('family').req(f'/api/profile/elders/{eid}')[1]['health_status'])

        path=f"{url}/{rows['family']['user_id']}"
        self.assertEqual(elder.req(path,{'can_view_health':'false'})[0],400)
        self.assertEqual(elder.req(path,{'consent_status':'revoked'})[0],200)
        self.assertEqual(elder.req(path,{'consent_status':'active'})[0],400)
        self.assertEqual(elder.req(url,booking)[0],409)
        self.assertEqual(self.client('family').req('/api/orders',order)[0],403)
        with app.database(self.db_path) as db:
            records=db.execute("SELECT event,consent_status,can_book,can_view_health,actor_id FROM elder_consent_events WHERE elder_id=? ORDER BY id",(eid,)).fetchall()
            actor=db.execute("SELECT user_id FROM elders WHERE id=?",(eid,)).fetchone()[0]
            self.assertEqual([tuple(r) for r in records],[
                ('add','active',1,0,actor),('add','active',0,1,actor),('update','revoked',0,0,actor)])

    def test_elder_add_does_not_replace_pending_application_or_evidence(self):
        fam=self.client('family2');elder=self.client('elder')
        self.assertEqual(fam.req('/api/profile/elders/link',{'elder_username':'elder','relationship':'朋友'})[0],201)
        req={'family_username':'family2','relationship':'邻居','can_book':True,'can_view_health':False}
        original=elder.req('/api/elder/consents')[1]['consents']
        self.assertEqual(elder.req('/api/elder/consents',req)[0],409)
        self.assertEqual(elder.req('/api/elder/consents')[1]['consents'],original)
        # A previously archived community-verification item also cannot be replaced via add.
        with app.database(self.db_path,write=True) as db:
            db.execute("UPDATE elder_access SET consent_status='pending_verify',can_book=0,can_view_health=0 WHERE elder_id=1 AND user_id=7")
            app.save_consent_evidence(db,7,1,app.parse_consent_evidence({'consent_evidence':fixture_signature()}))
            expected=tuple(db.execute("SELECT * FROM elder_consent_evidence WHERE elder_id=1 AND family_user_id=7").fetchone())
        self.assertEqual(elder.req('/api/elder/consents',req)[0],409)
        flagged={r['user_id']:r['requires_community_review'] for r in elder.req('/api/elder/consents')[1]['consents']}
        self.assertIs(flagged[7],True)
        self.assertIs(flagged[5],False)
        self.assertEqual(elder.req('/api/elder/consents/7',{'consent_status':'active','can_book':True})[0],409)
        with app.database(self.db_path) as db:
            self.assertEqual(tuple(db.execute("SELECT * FROM elder_consent_evidence WHERE elder_id=1 AND family_user_id=7").fetchone()),expected)
            self.assertEqual(tuple(db.execute("SELECT consent_status,can_book,can_view_health FROM elder_access WHERE elder_id=1 AND user_id=7").fetchone()),('pending_verify',0,0))

    def test_confidential_complaints_paginate_after_scope_and_filter(self):
        elder, other, admin = [self.client(name) for name in ('elder','elder2','admin')]
        with app.database(self.db_path,write=True) as db:
            db.executemany("INSERT INTO complaints(reporter_id,reporter_role,category,content,status) VALUES(?,'elder','其他服务异议',?,?)",
                           [(1,'测试记录'+str(i),'open' if i % 2 else 'resolved') for i in range(23)] +
                           [(6,'另一个老人的记录','open') for _ in range(4)])
        identifiers=[]
        for page,size in ((1,10),(2,10),(3,3),(4,0)):
            code,body = elder.req(f'/api/complaints?page={page}')
            self.assertEqual(code,200)
            self.assertEqual((body['page'],body['page_size'],body['pages'],body['total']),(page,10,3,23))
            self.assertEqual(len(body['complaints']),size)
            self.assertTrue(all(r['reporter_id']==1 for r in body['complaints']))
            identifiers.extend(r['id'] for r in body['complaints'])
        self.assertEqual(len(set(identifiers)),23)
        self.assertEqual(other.req('/api/complaints')[1]['total'],4)
        self.assertEqual(admin.req('/api/complaints?page=3')[1]['total'],27)
        last = elder.req('/api/complaints?status=resolved&page=2')[1]
        self.assertEqual((last['total'],last['pages'],len(last['complaints'])),(12,2,2))
        self.assertEqual(self.client('family').req('/api/complaints')[1]['total'],0)
        self.assertEqual(self.client('worker').req('/api/complaints?page=2')[0],403)
        self.assertEqual(elder.req('/api/complaints?status=invalid')[0],400)
        self.assertEqual(elder.req('/api/complaints?page=0')[0],400)

    def test_feedback_support_and_order_pages_share_size_and_stable_ids(self):
        populate(self.db_path)
        admin=self.client('admin')
        for path,items,key in (('feedback','reviews',lambda r:r['order_id']),('support/orders','threads',lambda r:(r['order_id'],r['thread_key'])),('orders','orders',lambda r:r['id'])):
            first=admin.req('/api/'+path+'?page=1')[1];second=admin.req('/api/'+path+'?page=2')[1]
            with self.subTest(path=path):
                self.assertGreater(first['total'],10)
                self.assertEqual(len(first[items]),10)
                self.assertEqual(first['page_size'],second['page_size'])
                self.assertEqual((first['page_size'],first['pages']),(10,(first['total']+9)//10))
                self.assertTrue(set(map(key,first[items])).isdisjoint(map(key,second[items])))

    # 1. Public Overview, Emergency SOS & Desensitized Visit Code Verification (P0 #1 & #2)
    def test_public_overview_and_visit_code_verification_privacy(self):
        anon = self.client()
        status, overview = anon.req('/api/public/overview')
        self.assertEqual(status, 200)
        self.assertEqual(len(overview['services']), 18)
        self.assertTrue(overview['official_hotline'])
        self.assertGreaterEqual(len(overview['emergency_contacts']), 3)
        self.assertTrue(all('price_hint' in s and 'scope_included' in s for s in overview['services']))

        # Seed order #3 has active code 482916
        status, res = anon.req('/api/public/verify?code=482916')
        self.assertEqual(status, 200)
        self.assertTrue(res['valid'])
        self.assertEqual(res['worker_name'], '周敏')
        self.assertNotIn('address', res)
        self.assertNotIn('phone', res)
        self.assertNotIn('长青楼', json.dumps(res, ensure_ascii=False))

        # Invalid format / non-existent code
        status, bad = anon.req('/api/public/verify?code=000000')
        self.assertEqual(status, 200)
        self.assertFalse(bad['valid'])

        # Reassigning order #3 immediately invalidates old visit code and issues a new one
        admin = self.client('admin')
        st, reassigned = admin.req('/api/orders/3/reassign', {
            'worker_id': 4, 'force_override':True,'note': '原人员临时调整', 'reassignment_plan': '改由许乐按原时间上门'
        })
        self.assertEqual(st, 200)
        self.assertNotEqual(reassigned['visit_code'], '482916')
        self.assertEqual(reassigned['reassignment_plan'], '改由许乐按原时间上门')
        _, old_check = anon.req('/api/public/verify?code=482916')
        self.assertFalse(old_check['valid'])
        _, new_check = anon.req('/api/public/verify?code=' + reassigned['visit_code'])
        self.assertTrue(new_check['valid'])
        self.assertEqual(new_check['worker_name'], '许乐')

    # 2. 4-Role Registration (Elder vs Family) & Consent Lifecycle
    def test_four_role_registration_and_consent_lifecycle(self):
        anon = self.client()
        st, reg_elder = anon.req('/api/register', {
            **signup_identity(73), 'username': 'elder_new', 'name': '王奶奶',
            'address': '长青社区桂花园 3 栋 201', 'zone': '长青片区',
            'new_password': 'Password123!', 'confirm_password': 'Password123!',
        })
        self.assertEqual(st, 201)
        self.assertEqual(reg_elder['role'], 'elder')
        self.assertTrue(reg_elder['recovery_code'])

        st, reg_fam = anon.req('/api/register', {
            **signup_identity(60), 'username': 'fam_new', 'name': '王小军',
            'new_password': 'Password123!', 'confirm_password': 'Password123!',
        })
        self.assertEqual(st, 201)
        self.assertEqual(reg_fam['role'], 'family')

        fam = Client(self.base)
        self.assertEqual(fam.login('fam_new', 'Password123!')[0], 200)
        elder = Client(self.base)
        self.assertEqual(elder.login('elder_new', 'Password123!')[0], 200)
        _, e_session = elder.req('/api/session')
        elder_id = e_session['elder_id']
        self.assertIsNotNone(elder_id)

        # Family links to registered elder -> pending_elder (blocked from booking until elder approves!)
        st, linked = fam.req('/api/profile/elders/link', {'elder_username': 'elder_new', 'relationship': '儿子'})
        self.assertEqual(st, 201)
        self.assertEqual(linked['consent_status'], 'pending_elder')

        st, blocked = fam.req('/api/orders', {'elder_id': elder_id, 'service_id': 1, 'slot': future_slot(6, 10)})
        self.assertEqual(st, 403)

        # Elder sees pending consent & approves with can_book=True, can_view_health=False
        st, cdata = elder.req('/api/elder/consents')
        self.assertEqual(st, 200)
        self.assertEqual(len(cdata['consents']), 1)
        fam_uid = cdata['consents'][0]['user_id']
        st, _ = elder.req(f'/api/elder/consents/{fam_uid}', {
            'consent_status': 'active', 'can_book': True, 'can_view_health': False
        })
        self.assertEqual(st, 200)

        # Now family can book, but health details are redacted!
        st, detail = fam.req(f'/api/profile/elders/{elder_id}')
        self.assertEqual(st, 200)
        self.assertIn('未开放', detail['health_status'])
        st, order = fam.req('/api/orders', {'elder_id': elder_id, 'service_id': 1, 'slot': future_slot(6, 10)})
        self.assertEqual(st, 201)

        # Elder sees the family-booked order automatically!
        st, elder_order = elder.req(f"/api/orders/{order['id']}")
        self.assertEqual(st, 200)
        self.assertEqual(elder_order['requester_role'], 'family')

        # Elder revokes consent -> family immediately blocked from booking again
        st, _ = elder.req(f'/api/elder/consents/{fam_uid}', {'consent_status': 'revoked'})
        self.assertEqual(st, 200)
        st, blocked2 = fam.req('/api/orders', {'elder_id': elder_id, 'service_id': 1, 'slot': future_slot(7, 10)})
        self.assertEqual(st, 403)

    # 3. Evidence-backed unregistered elder workflow
    def test_unregistered_elder_pending_verify_and_admin_verify(self):
        fam = self.client('family')
        admin = self.client('admin')
        worker = self.client('worker')
        fields = {
            'full_name': '测试老人甲', 'name': '李叔叔', 'relationship': '邻居',
            'address': '虚构地址2栋101', 'zone': '长青片区',
            'access_info': '1楼平层无台阶', 'safety_risks': '有猫',
        }
        self.assertEqual(fam.req('/api/profile/elders', fields)[0],400)
        self.assertEqual(fam.req('/api/profile/elders',{**fields,'consent_evidence':{'kind':'signature','mime':'image/png','data':'AAAA'}})[0],400)
        st, added = fam.req('/api/profile/elders', {**fields,'consent_evidence':fixture_signature()})
        self.assertEqual(st,201)
        eid = added['id']
        st, elders = fam.req('/api/profile/elders')
        rec = next(e for e in elders if e['id']==eid)
        self.assertEqual((rec['consent_status'],rec['can_book'],rec['can_view_health'],rec['evidence_kind']),('pending_verify',0,0,'signature'))
        self.assertNotIn(eid,[e['id'] for e in fam.req('/api/catalog')[1]['elders']])
        order = {'elder_id':eid,'service_id':3,'slot':future_slot(8,11)}
        self.assertEqual(fam.req('/api/orders',order)[0],403)
        # Community may independently arrange help, but an unverified family must not see its order.
        st, proxy = admin.req('/api/orders',{'elder_id':eid,'service_id':4,'slot':future_slot(9,10),'source_channel':'phone'})
        self.assertEqual(st,201)
        self.assertEqual(fam.req('/api/orders/'+str(proxy['id']))[0],404)

        self.assertEqual(fam.req(f'/api/profile/elders/{eid}',fields)[0],403)
        path = f'/api/admin/consents/evidence?family_user_id=5&elder_id={eid}'
        for c in (fam,worker,self.client()):
            self.assertIn(c.req(path)[0],(401,403))
        st, evidence = admin.req(path)
        self.assertEqual(st,200)
        self.assertEqual(evidence['data'],fixture_signature()['data'])
        pending = next(v for v in admin.req('/api/admin/elders')[1]['pending_verifications'] if v['elder_id']==eid)
        self.assertEqual(pending['evidence_kind'],'signature')
        verify = {'family_user_id':5,'elder_id':eid}
        self.assertEqual(admin.req('/api/admin/consents/verify',verify)[0],400)
        self.assertEqual(admin.req('/api/admin/consents/verify',{**verify,'reviewed':True})[0],409)
        prof = fam.req('/api/profile')[1]
        self.assertEqual(fam.req('/api/profile',{**prof,'identity_number':'1234'})[0],400)
        st, info = fam.req('/api/profile',{**prof,**fixture_identity(),'identity_status':'verified'})
        self.assertEqual((st,info['identity_status']),(200,'pending'))
        self.assertEqual(worker.req('/api/admin/identity')[0],403)
        self.assertEqual(fam.req('/api/admin/identity')[0],403)
        self.assertEqual(len(admin.req('/api/admin/identity')[1]['items']),1)
        self.assertEqual(admin.req('/api/admin/identity/verify',{'user_id':5,'approved':True})[0],200)
        self.assertEqual(fam.req('/api/profile')[1]['identity_status'],'verified')
        st, verified = admin.req('/api/admin/consents/verify',{**verify,'reviewed':True})
        self.assertEqual((st,verified['consent_status']),(200,'active'))
        self.assertEqual(fam.req('/api/orders',order)[0],201)
        self.assertEqual(fam.req('/api/profile',{**prof,**fixture_identity(),'residence':'虚构新地址'})[1]['identity_status'],'pending')

    # 4. Minimum-Necessary Safety Card Privacy Boundary & Handover Inheritance (P0 #2 + P1 #7)
    def test_safety_card_privacy_and_handover_inheritance(self):
        worker = self.client('worker')
        # Order #6 is accepted by worker #3 (周敏) for elder #1 (陈阿姨)
        st, order = worker.req('/api/orders/6')
        self.assertEqual(st, 200)
        # Worker sees safety brief & tools & address, NOT private notes or ID card
        self.assertTrue(order['address'])
        self.assertEqual(order['note'], '')
        self.assertTrue(order['required_tools'])
        self.assertIsNotNone(order['visit_brief'])
        self.assertIn('电梯', order['visit_brief']['access_info'])
        self.assertNotIn('identity_number', order['visit_brief'])

        elder = self.client('elder')
        # Worker starts & completes with updated handover note
        self.assertEqual(worker.req('/api/orders/6/start', {})[0], 409)
        self.assertEqual(worker.req('/api/orders/6/visit', {})[0], 409)
        self.assertEqual(elder.req('/api/orders/6/arrival', {'visit_code':'111111'})[0], 409)
        self.assertEqual(elder.req('/api/orders/6/arrival', {'visit_code':'639412'})[0], 200)
        self.assertEqual(worker.req('/api/orders/6/start', {})[0], 200)
        st, visited = worker.req('/api/orders/6/visit', {
            'outcome': 'completed',
            'note': '朗读了晚报并陪伴聊天。',
            'handover_note': '新交接：老人偏好大声朗读本地新闻版面。',
            'deliverables': [{'id': d['id'], 'status': 'done', 'note': '完成'} for d in order['deliverables']],
        })
        self.assertEqual(st, 200)
        # After recording outcome, address & safety brief are hidden from worker!
        self.assertEqual(visited['address'], '')
        self.assertIsNone(visited['visit_brief'])

        # Confirm by elder -> order closed, visit code cleared
        elder = self.client('elder')
        st, closed = elder.req('/api/orders/6/confirm', {})
        self.assertEqual(st, 200)
        self.assertEqual(closed['confirmed_by_role'], 'elder')
        self.assertEqual(closed['visit_code'], '')

        # Next worker assigned to elder #1 inherits the updated handover_note!
        admin = self.client('admin')
        self.assertEqual(admin.req('/api/orders/1/approve', {})[0], 200)
        self.assertEqual(admin.req('/api/orders/1/assign', {'worker_id': 4,'force_override':True,'note':'已确认偏好调整'})[0], 200)
        worker2 = self.client('worker2')
        st, w2_order = worker2.req('/api/orders/1')
        self.assertEqual(st, 200)
        self.assertIn('大声朗读本地新闻', w2_order['visit_brief']['handover_note'])

    # 5. Elder Same-Day Decline (E12)
    def test_elder_can_decline_accepted_visit_directly(self):
        elder = self.client('elder')
        worker = self.client('worker')
        # Order #6 is accepted by worker #3
        st, res = elder.req('/api/orders/6/elder_decline', {'note': '今天头晕想休息，请改天再来'})
        self.assertEqual(st, 200)
        self.assertEqual(res['status'], 'approved')
        self.assertIsNone(res['worker_id'])
        self.assertEqual(res['visit_code'], '')
        # Worker immediately loses access to order #6
        self.assertEqual(worker.req('/api/orders/6')[0], 404)

    # 6. Partial Delivery, Deliverables Checklist, Reopen & Confidential Complaint Isolation (P0 #5)
    def test_partial_delivery_reopen_and_confidential_complaints(self):
        worker = self.client('worker')
        elder = self.client('elder')
        admin = self.client('admin')
        self.assertEqual(worker.req('/api/orders/6/start', {})[0], 409)
        self.assertEqual(worker.req('/api/orders/6/visit', {})[0], 409)
        self.assertEqual(elder.req('/api/orders/6/arrival', {'visit_code':'111111'})[0], 409)
        self.assertEqual(elder.req('/api/orders/6/arrival', {'visit_code':'639412'})[0], 200)
        self.assertEqual(worker.req('/api/orders/6/start', {})[0], 200)
        _, cur = worker.req('/api/orders/6')
        delivs = [
            {'id': cur['deliverables'][0]['id'], 'status': 'done', 'note': '已朗读'},
            {'id': cur['deliverables'][1]['id'], 'status': 'incomplete', 'note': '中途亲友来访未完成'},
        ]
        # Partial requires pending_items
        self.assertEqual(worker.req('/api/orders/6/visit', {'outcome': 'partial', 'note': '部分完成'})[0], 400)
        st, partial = worker.req('/api/orders/6/visit', {
            'outcome': 'partial', 'note': '完成了前半部分朗读。',
            'pending_items': '待补完剩余报刊朗读与偏好登记', 'deliverables': delivs,
        })
        self.assertEqual(st, 200)
        self.assertEqual(partial['outcome'], 'partial')
        self.assertEqual(elder.req('/api/orders/6/confirm', {})[0], 200)

        # Elder reopens a follow-up linked order carrying pending deliverables
        st, reopened = elder.req('/api/orders/6/reopen', {'slot': future_slot(9, 15), 'note': '请补完未完成事项'})
        self.assertEqual(st, 201)
        self.assertEqual(reopened['parent_order_id'], 6)
        self.assertEqual(reopened['priority'], 'high')
        self.assertEqual(len(reopened['deliverables']), 1)

        # Confidential complaint: elder submits anonymously -> worker strictly gets 403!
        st, comp = elder.req('/api/complaints', {
            'order_id': 6, 'category': '服务质量与遗漏', 'content': '希望完整落实预约事项', 'anonymous': True
        })
        self.assertEqual(st, 201)
        self.assertEqual(worker.req('/api/complaints')[0], 403)
        self.assertEqual(worker.req('/api/complaints', {'category': '其他服务异议', 'content': 'x'})[0], 403)

        st, admin_list = admin.req('/api/complaints')
        self.assertEqual(st, 200)
        self.assertEqual(admin_list['complaints'][0]['reporter_name'], '匿名反映人')
        cid = comp['id']
        st, updated = admin.req(f'/api/complaints/{cid}', {
            'status': 'resolved', 'handler_name': '社区督导张科长', 'deadline_at': '2026-12-26',
            'resolution_note': '已安排独立回访并优先派单补办。'
        })
        self.assertEqual(st, 200)
        self.assertEqual(updated['status'], 'resolved')

    # 7. Smart Dispatch: Skill Mismatch Guard, Force Override & Cross-Zone Buffer Warning (P1 #7)
    def test_smart_dispatch_skill_guard_and_cross_zone_warning(self):
        admin = self.client('admin')
        # Order #5 is 灯具维修与更换 (required_skill='维修') at +2 days 14:00 in 银杏片区
        # Worker #3 (周敏) lacks '维修' skill AND has Order #6 at +2 days 15:00 in 长青片区!
        self.assertEqual(admin.req('/api/orders/5/approve', {})[0], 200)
        st, detail = admin.req('/api/orders/5')
        self.assertEqual(st, 200)
        cands = {c['id']: c for c in detail['dispatch_candidates']}
        self.assertTrue(cands[4]['skill_match'])
        self.assertFalse(cands[3]['skill_match'])
        self.assertTrue(any('跨片区路程缓冲不足' in w for w in cands[3]['warnings']))

        # Assigning skill-mismatched worker without force_override is blocked with 409
        st, err = admin.req('/api/orders/5/assign', {'worker_id': 3})
        self.assertEqual(st, 409)
        self.assertIn('缺少该服务所需技能', err['error'])

        # Assigning matched worker #4 succeeds cleanly
        st, assigned = admin.req('/api/orders/5/assign', {'worker_id': 4})
        self.assertEqual(st, 200)
        self.assertEqual(assigned['worker_id'], 4)
        self.assertRegex(assigned['visit_code'], r'^[0-9]{6}$')

    # 8. Omni-Channel Proxy Booking, Duplicate Check & Phone Follow-up Feedback (P1 #6)
    def test_omni_channel_proxy_booking_and_phone_feedback(self):
        admin = self.client('admin')
        slot = future_slot(2, 11)
        # Elder #1 already has Order #1 on +2 days at 10:00 -> duplicate check warns same-day record
        st, dup = admin.req(f'/api/orders/check-duplicate?elder_id=1&slot={slot}')
        self.assertEqual(st, 200)
        self.assertGreaterEqual(len(dup['matches']), 1)

        st, proxy = admin.req('/api/orders', {
            'elder_id': 3, 'service_id': 6, 'slot': future_slot(10, 9),
            'source_channel': 'phone', 'priority': 'urgent',
            'assessment_basis': '独居老人来电询问助餐补贴', 'offline_ref': 'TEL-001',
            'note': '电话登记', 'auto_approve': True,
        })
        self.assertEqual(st, 201)
        self.assertEqual(proxy['status'], 'approved')
        self.assertEqual(proxy['source_channel'], 'phone')
        self.assertEqual(proxy['priority'], 'urgent')

        # Record phone follow-up feedback on closed Order #4
        st, pf = admin.req('/api/feedback/phone', {
            'order_id': 4, 'rating': 4, 'reviewer_role': 'elder',
            'comment': '电话回访老人表示满意，希望下次提前五分钟敲门。'
        })
        self.assertEqual(st, 201)
        st, fb = admin.req('/api/feedback?source=phone_followup')
        self.assertEqual(st, 200)
        self.assertEqual(fb['total'], 1)
        self.assertEqual(fb['reviews'][0]['source'], 'phone_followup')

    # 9. Recurring Service Plans Generation, Conflict Detection & Pause/Resume (P1 #8)
    def test_recurring_service_plans_and_conflict_detection(self):
        fam = self.client('family')
        st, plans = fam.req('/api/plans')
        self.assertEqual(st, 200)
        self.assertGreaterEqual(len(plans['plans']), 1)
        pid = plans['plans'][0]['id']

        st, gen = fam.req(f'/api/plans/{pid}/generate', {})
        self.assertEqual(st, 200)
        self.assertGreaterEqual(len(gen['created']), 1)

        # Idempotent re-generation skips already generated slots
        st, gen2 = fam.req(f'/api/plans/{pid}/generate', {})
        self.assertEqual(st, 200)
        self.assertEqual(len(gen2['created']), 0)
        self.assertGreaterEqual(len(gen2['skipped']), 1)

        # Pause plan prevents generation
        self.assertEqual(fam.req(f'/api/plans/{pid}', {'status': 'paused'})[0], 200)
        self.assertEqual(fam.req(f'/api/plans/{pid}/generate', {})[0], 409)
        self.assertEqual(fam.req(f'/api/plans/{pid}', {'status': 'active'})[0], 200)

    # 10. 3-Way Order Chat (Elder + Family + Worker) with Role Badges & Image Attachment
    def test_three_way_order_chat_and_image_upload(self):
        elder = self.client('elder')
        fam = self.client('family')
        worker = self.client('worker')
        # Order #6 is accepted by worker #3 for elder #1 (陈阿姨), linked to family #5 (陈宁)
        st, m1 = elder.req('/api/orders/6/chat/visit-3', {'body': '周师傅您好，我在家等您。', 'request_id': 'a' * 32})
        self.assertEqual(st, 201)
        self.assertEqual(m1['sender_role'], 'elder')
        self.assertEqual(m1['sender_role_label'], '老人本人')

        st, m2 = fam.req('/api/orders/6/chat/visit-3', {'body': '门禁密码没变，麻烦多关照。', 'request_id': 'b' * 32})
        self.assertEqual(st, 201)
        self.assertEqual(m2['sender_role'], 'family')

        # Worker sees both messages with unread count = 2 and can reply with JPEG image
        st, ch = worker.req('/api/orders/6/chat')
        self.assertEqual(st, 200)
        visit_ch = [c for c in ch['channels'] if c['key'] == 'visit-3'][0]
        self.assertEqual(visit_ch['unread'], 2)

        img_b64 = base64.b64encode((app.BASE / 'demo_media' / 'lamp.jpg').read_bytes()).decode('ascii')
        st, m3 = worker.req('/api/orders/6/chat/visit-3', {
            'body': '收到，已出发。', 'request_id': 'c' * 32, 'image': img_b64
        })
        self.assertEqual(st, 201)
        self.assertIn('image', m3)
        st, img_bytes = elder.req(f"/api/orders/6/chat/visit-3/image/{m3['id']}")
        self.assertEqual(st, 200)
        self.assertTrue(img_bytes.startswith(b'\xff\xd8'))

    # 11. Concurrency Safety on Dispatch & Password Recovery Security
    def test_concurrent_dispatch_and_password_recovery(self):
        admin = self.client('admin')
        fam = self.client('family')
        slot = future_slot(12, 10)
        st1, o1 = fam.req('/api/orders', {'elder_id': 1, 'service_id': 1, 'slot': slot})
        st2, o2 = fam.req('/api/orders', {'elder_id': 3, 'service_id': 1, 'slot': slot})
        self.assertEqual((st1, st2), (201, 201))
        self.assertEqual(admin.req(f"/api/orders/{o1['id']}/approve", {})[0], 200)
        self.assertEqual(admin.req(f"/api/orders/{o2['id']}/approve", {})[0], 200)

        def assign_one(oid):
            c = self.client('admin')
            return c.req(f'/api/orders/{oid}/assign', {'worker_id': 3})[0]

        with ThreadPoolExecutor(max_workers=2) as pool:
            codes = sorted(pool.map(assign_one, (o1['id'], o2['id'])))
        self.assertEqual(codes, [200, 409])

        # Password recovery code generation & reset invalidates old session
        elder = self.client('elder')
        st, rec = elder.req('/api/profile/recovery', {'current_password': 'Demo2027!'})
        self.assertEqual(st, 200)
        anon = self.client()
        st, reset = anon.req('/api/password/reset', {
            'username': 'elder', 'recovery_code': rec['recovery_code'],
            'new_password': 'NewPassword2027!', 'confirm_password': 'NewPassword2027!',
        })
        self.assertEqual(st, 200)
        self.assertEqual(elder.req('/api/orders')[0], 401)
        self.assertEqual(anon.login('elder', 'NewPassword2027!')[0], 200)

    # 12. Security Headers, Origin Check & Demo Populators
    def test_security_headers_origin_and_populators(self):
        anon = self.client()
        st, _ = anon.req('/api/login', {'username': 'elder', 'password': 'Demo2027!'},
                         headers={'Origin': 'http://evil.example'})
        self.assertEqual(st, 403)

        pop_db = Path(self.tmp.name) / 'pop.sqlite3'
        self.assertEqual(populate(pop_db), 200)
        self.assertEqual(populate(pop_db), 0)
        self.assertGreater(populate_new_services(pop_db, more=False), 0)
        self.assertGreater(populate_new_services(pop_db, more=True), 0)
        self.assertEqual(len(populate_visit_chats(pop_db)), 3)
        self.assertGreater(populate_support_chats(pop_db), 0)


if __name__ == '__main__':
    unittest.main()
