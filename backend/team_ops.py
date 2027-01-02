"""Shared dispatch, attendance and attributable administration records."""
from datetime import datetime, timedelta, timezone
import re

from backend.v2_features import FeatureError, LOCAL_TIME, PAGE_SIZE, page_meta

ATTENDANCE = {'present': '到岗', 'leave': '请假', 'absent': '缺勤'}
ORDER_ACTIONS = {
    'create': '代录服务单', 'approve': '审核通过', 'reject': '驳回服务单',
    'assign': '人工派单', 'reassign': '改派服务单', 'reschedule': '调整预约时间',
    'reopen': '发起续办', 'confirm': '确认结单', 'cancel': '取消服务单',
    'offer': '发布待接服务单', 'visit': '登记服务结果',
}
ADMIN_ROUTES = {
    '/api/admin/identity/verify': ('家属认证核验', 'user_id'),
    '/api/admin/consents/verify': ('代办授权核验', 'elder_id'),
    '/api/feedback/phone': ('电话回访代录', 'order_id'),
    '/api/plans': ('创建周期计划', 'id'),
    '/api/care/quick': ('登记服务对象', 'id'),
    '/api/care/follow': ('登记观察跟进', 'id'),
    '/api/care/call': ('登记主动关怀', 'id'),
    '/api/care/subsidy': ('登记资格核实', 'id'),
    '/api/care/change': ('调整周期排期', 'id'),
}
ADMIN_PATTERNS = (
    (r'/api/complaints/(\d+)', '投诉处理'),
    (r'/api/feedback/(\d+)', '服务反馈跟进'),
    (r'/api/plans/(\d+)/generate', '生成周期工单'),
    (r'/api/plans/(\d+)', '更新周期计划'),
    (r'/api/orders/(\d+)/arrival', '核实上门到场'),
    (r'/api/orders/(\d+)/card', '核对现场事项'),
)
UTC_NOW = "strftime('%Y-%m-%dT%H:%M:%SZ','now')"
DISPATCH_DUE = f"""EXISTS (SELECT 1 FROM team_dispatch_posts dp WHERE dp.order_id=o.id
                      AND dp.state='open' AND dp.deadline_at<={UTC_NOW})"""


def record_activity(db, actor_id, kind, subject='', detail=''):
    db.execute('INSERT INTO admin_activity(actor_id,kind,subject,detail) VALUES(?,?,?,?)',
               (actor_id, kind, str(subject), detail))


def record_admin_request(db, user, path, payload, result):
    if path in ADMIN_ROUTES:
        kind, key = ADMIN_ROUTES[path]
        subject = payload.get(key) or (result.get(key) if isinstance(result, dict) else None)
    else:
        for pattern, kind in ADMIN_PATTERNS:
            match = re.fullmatch(pattern, path)
            if match:
                subject = match[1]
                break
        else:
            return
    status = (result.get('status') or result.get('identity_status') or result.get('consent_status')
              if isinstance(result, dict) else None)
    label = {
        'open': '待受理', 'investigating': '处理中', 'resolved': '已完成',
        'verified': '已核验', 'incomplete': '退回补充', 'revoked': '未通过',
        'active': '生效', 'paused': '暂停', 'ended': '结束',
    }.get(status, '')
    record_activity(db, user['id'], kind, subject or '', label)


def admin_activity(db, page, *, actor_id=None, kinds=()):
    selection = """SELECT a.id,a.actor_id,a.kind,a.subject,a.detail,a.created_at,u.name AS actor_name,0 AS is_order
        FROM admin_activity a JOIN users u ON u.id=a.actor_id"""
    args = []
    if kinds:
        selection += ' WHERE a.kind IN (' + ','.join('?' for _ in kinds) + ')'
        args.extend(kinds)
    else:
        action_label = 'CASE e.action ' + ' '.join('WHEN ? THEN ?' for _ in ORDER_ACTIONS) + ' ELSE e.action END'
        args.extend(value for pair in ORDER_ACTIONS.items() for value in pair)
        selection += f""" UNION ALL SELECT e.id,e.actor_id,{action_label},
            CAST(e.order_id AS TEXT),'',e.happened_at,u.name,1
            FROM order_events e JOIN users u ON u.id=e.actor_id WHERE u.role='admin'"""
    where = ' WHERE actor_id=?' if actor_id is not None else ''
    if actor_id is not None:
        args.append(actor_id)
    total = db.execute(f'SELECT count(*) FROM ({selection}){where}', args).fetchone()[0]
    entries = [dict(row) for row in db.execute(f'''SELECT * FROM ({selection}){where}
        ORDER BY created_at DESC,is_order,id DESC LIMIT ? OFFSET ?''',
        (*args, PAGE_SIZE, (page - 1) * PAGE_SIZE))]
    return {'entries': entries, **page_meta(total, page)}


def attendance(db, day):
    workers = db.execute("""
        SELECT u.id,u.name,a.status,a.updated_at,signer.name AS actor_name,
            (SELECT count(*) FROM orders o WHERE o.worker_id=u.id AND substr(o.slot,1,10)=a.day
                AND o.status IN ('assigned','accepted','submitted')) AS active_orders
        FROM users u LEFT JOIN worker_attendance a ON a.worker_id=u.id AND a.day=?
        LEFT JOIN users signer ON signer.id=a.recorded_by
        WHERE u.role='worker' ORDER BY u.name,u.id""", (day,))
    return {'day': day, 'workers': [dict(row) for row in workers]}


def save_attendance(db, day, worker_id, status, user):
    if not isinstance(status, str) or status not in ATTENDANCE:
        raise FeatureError(400, '请选择到岗、请假或缺勤。')
    worker = db.execute("SELECT name FROM users WHERE id=? AND role='worker'", (worker_id,)).fetchone()
    if not worker:
        raise FeatureError(404, '未找到服务人员。')
    existing = db.execute('SELECT status FROM worker_attendance WHERE day=? AND worker_id=?',
                          (day, worker_id)).fetchone()
    if not existing or existing['status'] != status:
        db.execute(f"""INSERT INTO worker_attendance(day,worker_id,status,recorded_by) VALUES(?,?,?,?)
            ON CONFLICT(day,worker_id) DO UPDATE SET status=excluded.status,
            recorded_by=excluded.recorded_by,updated_at={UTC_NOW}""", (day, worker_id, status, user['id']))
        record_activity(db, user['id'], '登记考勤', worker['name'], day + ' · ' + ATTENDANCE[status])
    return attendance(db, day)


def dispatch_deadline(slot):
    now = datetime.now(timezone.utc)
    service_time = datetime.fromisoformat(slot).replace(tzinfo=LOCAL_TIME)
    if service_time <= now:
        raise FeatureError(409, '预约时间已过，请先改约。')
    cutoff = min(now + timedelta(hours=2), service_time - timedelta(minutes=30))
    return max(now, cutoff).astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def open_dispatch(db, order_id):
    return db.execute(f"""SELECT *,deadline_at<={UTC_NOW} AS due FROM team_dispatch_posts
        WHERE order_id=? AND state='open'""", (order_id,)).fetchone()


def publish_dispatch(db, user, order_id, body):
    row = db.execute('SELECT status,slot,duration_hours FROM orders WHERE id=?', (order_id,)).fetchone()
    if not row or row['status'] != 'approved':
        raise FeatureError(409, '仅已审核、尚未派单的服务单可以发布。')
    if open_dispatch(db, order_id):
        raise FeatureError(409, '该服务单已发布，请在群聊中查看。')
    deadline = dispatch_deadline(row['slot'])
    dispatch_id = db.execute('INSERT INTO team_dispatch_posts(order_id,posted_by,slot,duration_hours,deadline_at) VALUES(?,?,?,?,?)',
                             (order_id, user['id'], row['slot'], row['duration_hours'], deadline)).lastrowid
    db.execute('INSERT INTO team_messages(sender_id,body,dispatch_id) VALUES(?,?,?)',
               (user['id'], body, dispatch_id))
    return dispatch_id


def resolve_dispatch(db, order_id, actor_id, state):
    db.execute("UPDATE team_dispatch_posts SET state=?,resolved_by=? WHERE order_id=? AND state='open'",
               (state, actor_id, order_id))


def unread_dispatches(db, worker_id):
    return db.execute(f'''SELECT count(*) FROM team_dispatch_posts d
        JOIN orders o ON o.id=d.order_id
        WHERE d.state='open' AND o.status='approved' AND d.deadline_at>{UTC_NOW}
        AND d.id>COALESCE((SELECT last_dispatch_id FROM team_dispatch_reads WHERE worker_id=?),0)''',
        (worker_id,)).fetchone()[0]


def mark_dispatch_read(db, worker_id, through):
    if not db.execute('SELECT 1 FROM team_dispatch_posts WHERE id=?', (through,)).fetchone():
        raise FeatureError(400, '未找到接单邀请。')
    db.execute('''INSERT INTO team_dispatch_reads(worker_id,last_dispatch_id) VALUES(?,?)
        ON CONFLICT(worker_id) DO UPDATE SET last_dispatch_id=max(last_dispatch_id,excluded.last_dispatch_id)''',
        (worker_id, through))


def manual_dispatch_queue(db):
    return [dict(row) for row in db.execute(f'''SELECT d.id AS dispatch_id,o.id AS order_id,s.name AS service_name,
        o.slot,o.duration_hours,d.deadline_at,1 AS due
        FROM team_dispatch_posts d JOIN orders o ON o.id=d.order_id JOIN services s ON s.id=o.service_id
        WHERE d.state='open' AND o.status='approved' AND d.deadline_at<={UTC_NOW} ORDER BY o.slot,o.id''')]


def team_group(db, user, limit):
    admin = user['role'] == 'admin'
    members = [dict(row) for row in db.execute(
        "SELECT id,name,role FROM users WHERE role IN ('admin','worker') ORDER BY role,name,id")]
    participants = len(members)
    messages = [dict(row) for row in db.execute(f"""SELECT m.id,m.body,m.created_at,m.sender_id,u.name AS sender_name,u.role,
        d.id AS dispatch_id,d.order_id,d.state,d.deadline_at,d.deadline_at<={UTC_NOW} AS due,
        signer.name AS resolved_name,s.name AS service_name,d.slot,d.duration_hours
        FROM team_messages m JOIN users u ON u.id=m.sender_id
        LEFT JOIN team_dispatch_posts d ON d.id=m.dispatch_id
        LEFT JOIN users signer ON signer.id=d.resolved_by LEFT JOIN orders o ON o.id=d.order_id
        LEFT JOIN services s ON s.id=o.service_id ORDER BY m.id DESC LIMIT ?""", (limit + 1,))]
    queue = [dict(row) for row in db.execute(f"""SELECT d.id AS dispatch_id,o.id AS order_id,s.name AS service_name,o.slot,
        o.duration_hours,d.deadline_at, d.deadline_at<={UTC_NOW} AS due
        FROM team_dispatch_posts d JOIN orders o ON o.id=d.order_id JOIN services s ON s.id=o.service_id
        WHERE d.state='open' AND o.status='approved' AND (d.deadline_at>{UTC_NOW} OR ?)
        ORDER BY due DESC,o.slot,o.id""", (admin,))]
    available = [dict(row) for row in db.execute(
        """SELECT o.id,s.name AS service_name,o.slot FROM orders o JOIN services s ON s.id=o.service_id
        WHERE o.status='approved' AND o.slot>strftime('%Y-%m-%dT%H:%M','now','+8 hours')
        AND NOT EXISTS (SELECT 1 FROM team_dispatch_posts d WHERE d.order_id=o.id AND d.state='open')
        ORDER BY o.slot,o.id""")] if admin else []
    return {'participants': participants, 'members': members, 'messages': list(reversed(messages[:limit])),
            'more': len(messages)>limit, 'queue': queue, 'available': available}
