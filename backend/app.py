from collections import deque
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from hashlib import pbkdf2_hmac, sha256
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
import argparse
import json
import re
import secrets
import base64
import sqlite3
from backend import care_ops as ops
from backend import team_ops as team
from backend import assistant
import threading
import time

from backend.migration import default_database, is_legacy, migrate_v1, backup_database, seed_local_demo_examples
from backend.order_chat import (
    CHAT_IMAGE_MAX, ChatError, RESIDENT_ROLES, ROLE_TAGS,
    channels_for, chat_request, decode_chat_image, inbox, support_accounts, support_request, unread_counts,
)
from backend.v2_features import (
    CHANNELS, COMPLAINT_CATEGORIES, COMPLAINT_STATUS, CONSENT_LABELS, OUTCOMES, PRIORITIES,
    MAX_CONSENT_VIDEO, parse_consent_evidence, save_consent_evidence, get_consent_evidence,
    family_identity, update_family_identity, list_family_identities, review_family_identity,
    PAGE_SIZE, page_meta, FAMILY_LOGIN_ALIASES, add_elder_delegate,
    FeatureError, admin_verify_consent, check_duplicate_orders, create_complaint,
    create_recurring_plan, dispatch_recommendations, generate_recurring_orders,
    generate_visit_code, get_visit_brief, link_family_to_existing_elder,
    list_complaints, list_elder_consents, list_recurring_plans, public_overview,
    public_verify_visit, save_visit_brief, seed_deliverables_for_order,
    update_complaint, update_elder_consent, update_handover_note, update_recurring_plan,
    valid_identity_number,
)

BASE = Path(__file__).resolve().parents[1]
LOCAL_TIME = timezone(timedelta(hours=8))
TOKEN_LIFETIME = 3 * 60 * 60
CUSTOM_SERVICE = '其它'
HISTORY_STATUSES = ('closed', 'rejected', 'cancelled')
HISTORY_SQL = "('closed','rejected','cancelled')"
FOLLOWUP_STATUS = {'pending': '待跟进', 'following': '跟进中', 'resolved': '已处理'}
STATUS = {
    'pending': '待审核', 'approved': '待派单', 'assigned': '待接单',
    'accepted': '待履约', 'submitted': '服务中', 'closed': '已完成',
    'rejected': '已驳回', 'cancelled': '已取消',
}
ACTIONS = {
    'approve': ({'admin'}, {'pending'}, 'approved', '审核通过'),
    'reject': ({'admin'}, {'pending'}, 'rejected', '审核驳回'),
    'cancel': ({'elder', 'family'}, {'pending', 'approved'}, 'cancelled', '取消申请'),
    'assign': ({'admin'}, {'approved'}, 'assigned', '派单'),
    'reassign': ({'admin'}, {'assigned'}, 'assigned', '改派'),
    'accept': ({'worker'}, {'assigned'}, 'accepted', '接单'),
    'decline': ({'worker'}, {'assigned'}, 'approved', '退单'),
    'elder_decline': ({'elder'}, {'assigned', 'accepted'}, 'approved', '今日不便上门'),
    'start': ({'worker'}, {'accepted'}, 'submitted', '开始服务'),
    'visit': ({'worker'}, {'submitted'}, 'submitted', '提交履约记录'),
    'confirm': ({'elder', 'family'}, {'submitted'}, 'closed', '确认完成'),
}
ELDER_DETAIL_LIMITS = {
    'identity_number': 24, 'former_employer': 120, 'marital_status': 30,
    'children_location': 120, 'health_status': 500, 'notes': 500,
}


class ApiError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


@contextmanager
def database(path, write=False):
    conn = sqlite3.connect(path, timeout=5, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute('PRAGMA foreign_keys = ON')
        if write:
            conn.execute('BEGIN IMMEDIATE')
        yield conn
        if write:
            conn.commit()
    except BaseException:
        if write:
            conn.rollback()
        raise
    finally:
        conn.close()


def initialize(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with database(path) as db:
        if is_legacy(db):
            backup = path.with_name(path.name + '.v1-backup.sqlite3')
            if not backup.exists():
                backup_database(path, backup)
            migrate_v1(db, BASE)
        has_users = db.execute("SELECT 1 FROM sqlite_master WHERE name='users'").fetchone()
        if not has_users:
            scripts = [
                'schema.sql', 'profile.sql', 'feedback.sql', 'chat.sql',
                'v2_extensions.sql', 'service_catalog.sql', 'seed.sql',
            ]
        else:
            scripts = ['feedback.sql', 'chat.sql', 'profile.sql', 'v2_extensions.sql', 'service_catalog.sql']
        try:
            sql = '\n'.join((BASE / 'database' / name).read_text(encoding='utf-8') for name in scripts)
            db.executescript('BEGIN IMMEDIATE;\n' + sql)
            if 'duration_hours' not in {col['name'] for col in db.execute('PRAGMA table_info(orders)')}:
                db.execute('ALTER TABLE orders ADD COLUMN duration_hours INTEGER NOT NULL DEFAULT 1 CHECK(duration_hours IN (1,2,3))')
            db.execute("""INSERT OR IGNORE INTO care_preferences(elder_id,quiet_from,quiet_to)
                SELECT elder_id,'12:30','14:00' FROM elder_visit_brief WHERE handover_note LIKE '%12:30-14:00%'""")
            # Complete missing catalogue rows without replacing recorded outcomes or follow-up subsets.
            for order in db.execute("""SELECT o.id,o.status,s.scope_included FROM orders o JOIN services s ON o.service_id=s.id
                    WHERE o.parent_order_id IS NULL AND o.custom_service_name='' AND EXISTS
                    (SELECT 1 FROM order_deliverables d WHERE d.order_id=o.id)"""):
                existing = {r[0] for r in db.execute('SELECT title FROM order_deliverables WHERE order_id=?',(order['id'],))}
                for title in re.split('[;；]',order['scope_included']):
                    if title.strip() and title.strip() not in existing:
                        db.execute("INSERT INTO order_deliverables(order_id,title,status,note) VALUES(?,?,'pending',?)",
                                   (order['id'],title.strip(),'历史未记录' if order['status']=='closed' else ''))
            db.commit()
        except BaseException:
            db.rollback()
            raise


def password_digest(password, salt):
    return pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), 240000).hex()


def validated_string(payload, key, limit, required=False):
    value = payload.get(key, '')
    if not isinstance(value, str):
        raise ApiError(400, '请检查填写内容。')
    value = value.strip()
    if len(value) > limit or (required and not value):
        raise ApiError(400, '必填项为空，或内容超过长度限制。')
    return value


def read_password(payload, key, minimum=1):
    value = payload.get(key, '')
    if not isinstance(value, str) or not minimum <= len(value) <= 96 or not value.strip():
        raise ApiError(400, f'密码须为 {minimum}–96 个字符。')
    return value


def confirmed_password(payload):
    password = read_password(payload, 'new_password', 8)
    if password != payload.get('confirm_password'):
        raise ApiError(400, '两次输入的新密码不一致。')
    return password


def issue_recovery_code(db, user_id):
    secret = secrets.token_hex(16)
    db.execute("""
        INSERT INTO account_recovery(user_id,code_digest) VALUES(?,?)
        ON CONFLICT(user_id) DO UPDATE SET code_digest=excluded.code_digest
    """, (user_id, sha256(secret.encode('ascii')).digest()))
    return '-'.join(secret[i:i + 4].upper() for i in range(0, len(secret), 4))


def register_account(db, payload):
    account_type = payload.get('role')
    age = None
    if account_type == 'worker':
        role = 'worker'
    elif account_type == 'user':
        birthday_value = validated_string(payload, 'birth_date', 10, True)
        today = datetime.now(LOCAL_TIME).date()
        try:
            birthday = date.fromisoformat(birthday_value)
            if birthday.isoformat() != birthday_value or birthday > today:
                raise ValueError
        except ValueError:
            raise ApiError(400, '证件出生日期无效，请重新识别。')
        age = today.year - birthday.year - ((today.month, today.day) < (birthday.month, birthday.day))
        entered_age = payload.get('age')
        if type(entered_age) is not int or not 0 <= age <= 150 or entered_age != age:
            raise ApiError(400, '填写的年龄与身份证出生日期不一致，请核对。')
        role = 'elder' if age > 60 else 'family'
    else:
        raise ApiError(400, '请选择注册身份：服务人员或用户。')
    username = validated_string(payload, 'username', 48, True)
    name = validated_string(payload, 'name', 40, True)
    password = confirmed_password(payload)
    if db.execute('SELECT 1 FROM users WHERE username=?', (username,)).fetchone():
        raise ApiError(409, '该账号已被使用，请换一个账号。')
    address = validated_string(payload, 'address', 160, role == 'elder')
    zone = validated_string(payload, 'zone', 40) or '长青片区'
    phone = validated_string(payload, 'phone', 24)
    if phone and (not re.fullmatch(r'\+?[0-9() -]+', phone) or not 7 <= sum(c.isdigit() for c in phone) <= 15):
        raise ApiError(400, '请填写有效的联系电话。')
    salt = secrets.token_hex(16)
    user_id = db.execute("""
        INSERT INTO users(username,name,role,salt,password_hash) VALUES(?,?,?,?,?)
    """, (username, name, role, salt, password_digest(password, salt))).lastrowid
    db.execute('INSERT INTO user_profiles(user_id,phone,age) VALUES(?,?,?)', (user_id, phone, age))
    if role == 'worker':
        db.execute('INSERT INTO worker_profiles(user_id,zone) VALUES(?,?)', (user_id, zone))
    if role == 'elder':
        elder_id = db.execute(
            'INSERT INTO elders(user_id,name,address,zone) VALUES(?,?,?,?)',
            (user_id, name, address, zone),
        ).lastrowid
        db.execute(
            'INSERT INTO elder_profiles(elder_id,full_name,phone,age) VALUES(?,?,?,?)',
            (elder_id, name, phone, age),
        )
        db.execute('INSERT INTO elder_profile_details(elder_id) VALUES(?)', (elder_id,))
        db.execute('INSERT INTO elder_visit_brief(elder_id) VALUES(?)', (elder_id,))
    return {'username': username, 'role': role, 'recovery_code': issue_recovery_code(db, user_id)}


def replace_password(db, user_id, password):
    salt = secrets.token_hex(16)
    db.execute('UPDATE users SET salt=?,password_hash=? WHERE id=?',
               (salt, password_digest(password, salt), user_id))


def reset_password(db, payload):
    username = validated_string(payload, 'username', 48, True)
    password = confirmed_password(payload)
    code = re.sub(r'[\s-]', '', validated_string(payload, 'recovery_code', 64)).lower()
    failure = '账号或密码恢复码无效。'
    if not re.fullmatch(r'[0-9a-f]{32}', code):
        raise ApiError(400, failure)
    target = db.execute("""
        SELECT u.id,u.salt,u.password_hash,r.code_digest FROM users u LEFT JOIN account_recovery r ON r.user_id=u.id
        WHERE u.username=?
    """, (username,)).fetchone()
    expected = (target['code_digest'] if target else None) or bytes(32)
    valid = secrets.compare_digest(sha256(code.encode('ascii')).digest(), expected)
    if not valid or target is None or target['code_digest'] is None:
        raise ApiError(400, failure)
    if secrets.compare_digest(password_digest(password, target['salt']), target['password_hash']):
        raise ApiError(400, '请设置与原密码不同的新密码。')
    replace_password(db, target['id'], password)
    return {'username': username, 'recovery_code': issue_recovery_code(db, target['id'])}


def verify_current_password(db, user, payload):
    current = read_password(payload, 'current_password')
    auth = db.execute('SELECT salt,password_hash FROM users WHERE id=?', (user['id'],)).fetchone()
    if not secrets.compare_digest(password_digest(current, auth['salt']), auth['password_hash']):
        raise ApiError(400, '当前密码不正确。')
    return current


def enrich_user(db, user):
    if user is None:
        return None
    data = {key: user[key] for key in ('id', 'username', 'name', 'role')}
    if user['role'] == 'elder':
        row = db.execute('SELECT id, address, zone FROM elders WHERE user_id=?', (user['id'],)).fetchone()
        if row:
            data['elder_id'] = row['id']
            data['address'] = row['address']
            data['zone'] = row['zone']
    return data


def profile_details(db, user):
    row = db.execute('SELECT gender,age,phone,email FROM user_profiles WHERE user_id=?', (user['id'],)).fetchone()
    base = {**enrich_user(db, user), **(dict(row) if row else {'gender': '', 'age': None, 'phone': '', 'email': ''})}
    if user['role'] == 'family':
        base.update(family_identity(db,user['id']))
    if user['role'] == 'admin':
        base['employee_number'] = f"CG-{user['id']:04d}"
    if user['role'] == 'worker':
        wp = db.execute('SELECT * FROM worker_profiles WHERE user_id=?', (user['id'],)).fetchone()
        base['worker_profile'] = dict(wp) if wp else {
            'gender': base['gender'], 'skills': '', 'certificate_info': '',
            'cert_valid_until': '', 'zone': '长青片区', 'max_daily_orders': 6,
        }
    if user['role'] == 'elder' and base.get('elder_id'):
        base['visit_brief'] = get_visit_brief(db, base['elder_id'])
    return base


def elder_private_profile(db, elder_id):
    row = db.execute('''SELECT d.identity_number,d.marital_status,p.content
        FROM elders e LEFT JOIN elder_profile_details d ON d.elder_id=e.id
        LEFT JOIN elder_identity_photos p ON p.elder_id=e.id WHERE e.id=?''', (elder_id,)).fetchone()
    return {
        'identity_number': (row['identity_number'] or '') if row else '',
        'marital_status': (row['marital_status'] or '') if row else '',
        'identity_photo': base64.b64encode(row['content']).decode('ascii') if row and row['content'] else '',
    }


def update_elder_private_profile(db, elder_id, payload):
    fields = {'identity_number', 'marital_status'} & payload.keys()
    if fields:
        original = db.execute('SELECT identity_number,marital_status FROM elder_profile_details WHERE elder_id=?',
                              (elder_id,)).fetchone()
        details = dict(original) if original else {'identity_number': '', 'marital_status': ''}
        if 'identity_number' in fields:
            number = validated_string(payload, 'identity_number', 18).upper()
            if number and number != details['identity_number'] and not valid_identity_number(number):
                raise ApiError(400, '请填写格式及校验位正确的18位身份证号。')
            details['identity_number'] = number
        if 'marital_status' in fields:
            details['marital_status'] = validated_string(payload, 'marital_status', 30)
        db.execute('''INSERT INTO elder_profile_details(elder_id,identity_number,marital_status)
            VALUES(?,?,?) ON CONFLICT(elder_id) DO UPDATE SET identity_number=excluded.identity_number,
            marital_status=excluded.marital_status''', (elder_id, details['identity_number'], details['marital_status']))
    if 'identity_photo' in payload:
        _, _, content = decode_chat_image(payload['identity_photo'])
        db.execute('''INSERT INTO elder_identity_photos(elder_id,content) VALUES(?,?)
            ON CONFLICT(elder_id) DO UPDATE SET content=excluded.content''', (elder_id, content))
    elif payload.get('remove_identity_photo') is True:
        db.execute('DELETE FROM elder_identity_photos WHERE elder_id=?', (elder_id,))


def person_fields(payload):
    gender = payload.get('gender', '')
    age = payload.get('age')
    phone = validated_string(payload, 'phone', 24)
    if gender not in ('', '男', '女', '其他', '不便透露'):
        raise ApiError(400, '请选择有效的性别选项。')
    if age is not None and (type(age) is not int or not 0 <= age <= 150):
        raise ApiError(400, '年龄须为 0 至 150 的整数。')
    if phone and (not re.fullmatch(r'\+?[0-9() -]+', phone) or not 7 <= sum(c.isdigit() for c in phone) <= 15):
        raise ApiError(400, '请填写有效的联系电话。')
    return gender, age, phone


def update_profile(db, user, payload):
    existing = profile_details(db, user)
    name = validated_string(payload, 'name', 40, True)
    username = validated_string({**existing, **payload}, 'username', 48, True)
    gender, age, phone = person_fields({'gender': existing['gender'], 'age': existing['age'], **payload})
    email = validated_string(payload, 'email', 120)
    if email and not re.fullmatch(r'[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+', email):
        raise ApiError(400, '请填写有效的电子邮箱。')
    if db.execute('SELECT 1 FROM users WHERE username=? AND id<>?', (username, user['id'])).fetchone():
        raise ApiError(409, '该账号已被使用，请换一个账号。')
    if user['role'] == 'family':
        update_family_identity(db,user['id'],existing['name'],name,payload)
    db.execute('UPDATE users SET name=?,username=? WHERE id=?', (name, username, user['id']))
    db.execute("""
        INSERT INTO user_profiles(user_id,gender,age,phone,email) VALUES(?,?,?,?,?)
        ON CONFLICT(user_id) DO UPDATE SET
            gender=excluded.gender,age=excluded.age,phone=excluded.phone,email=excluded.email
    """, (user['id'], gender, age, phone, email))
    if user['role'] == 'elder' and existing.get('elder_id'):
        update_elder_private_profile(db, existing['elder_id'], payload)
        address = validated_string(payload, 'address', 160) or existing.get('address', '')
        zone = validated_string(payload, 'zone', 40) or existing.get('zone', '长青片区')
        if address:
            db.execute('UPDATE elders SET address=?, zone=? WHERE id=?', (address, zone, existing['elder_id']))
        db.execute("""
            INSERT INTO elder_profiles(elder_id,full_name,gender,age,phone) VALUES(?,?,?,?,?)
            ON CONFLICT(elder_id) DO UPDATE SET
                full_name=excluded.full_name,gender=excluded.gender,age=excluded.age,phone=excluded.phone
        """, (existing['elder_id'], name, gender, age, phone))
    if user['role'] == 'worker' and 'zone' in payload:
        wp_zone = validated_string(payload, 'zone', 40) or '长青片区'
        wp_gender = gender if gender in ('男', '女') else ''
        db.execute("""
            INSERT INTO worker_profiles(user_id,gender,zone) VALUES(?,?,?)
            ON CONFLICT(user_id) DO UPDATE SET gender=excluded.gender,zone=excluded.zone
        """, (user['id'], wp_gender, wp_zone))
    updated = db.execute('SELECT id,username,name,role FROM users WHERE id=?', (user['id'],)).fetchone()
    return profile_details(db, updated)


def save_elder(db, user, payload, elder_id):
    user_id = user['id']
    if elder_id is not None:
        access = db.execute(
            "SELECT consent_status,can_view_health FROM elder_access WHERE user_id=? AND elder_id=?",
            (user_id, elder_id),
        ).fetchone()
        if not access or access['consent_status'] not in ('active', 'pending_verify'):
            raise ApiError(404, '未找到可编辑的服务对象（或老人尚未同意/已撤回授权）。')
        if not access['can_view_health']:
            raise ApiError(403, '老人未授权查看及修改健康档案，请由本人管理。')
    full_name = validated_string(payload, 'full_name', 40, True)
    name = validated_string(payload, 'name', 40) or full_name
    address = validated_string(payload, 'address', 160, True)
    zone = validated_string(payload, 'zone', 40) or '长青片区'
    relationship = validated_string(payload, 'relationship', 30, True)
    gender, age, phone = person_fields(payload)
    details = {field: validated_string(payload, field, limit) for field, limit in ELDER_DETAIL_LIMITS.items()}
    if elder_id is None:
        proof = parse_consent_evidence(payload)
        elder_id = db.execute(
            'INSERT INTO elders(user_id,name,address,zone) VALUES(NULL,?,?,?)',
            (name, address, zone),
        ).lastrowid
        # New unregistered elder: archive evidence, no access before manual review.
        db.execute("""
            INSERT INTO elder_access(user_id,elder_id,relationship,consent_status,can_book,can_view_health)
            VALUES(?,?,?,'pending_verify',0,0)
        """, (user_id, elder_id, relationship))
        save_consent_evidence(db,user_id,elder_id,proof)
    else:
        db.execute('UPDATE elders SET name=?,address=?,zone=? WHERE id=?', (name, address, zone, elder_id))
        db.execute(
            "UPDATE elder_access SET relationship=?, updated_at=strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE user_id=? AND elder_id=?",
            (relationship, user_id, elder_id),
        )
    db.execute("""
        INSERT INTO elder_profiles(elder_id,full_name,gender,age,phone) VALUES(?,?,?,?,?)
        ON CONFLICT(elder_id) DO UPDATE SET full_name=excluded.full_name,gender=excluded.gender,
            age=excluded.age,phone=excluded.phone
    """, (elder_id, full_name, gender, age, phone))
    db.execute("""
        INSERT INTO elder_profile_details
            (elder_id,identity_number,former_employer,marital_status,children_location,health_status,notes)
        VALUES (:elder_id,:identity_number,:former_employer,:marital_status,:children_location,:health_status,:notes)
        ON CONFLICT(elder_id) DO UPDATE SET identity_number=excluded.identity_number,
            former_employer=excluded.former_employer,marital_status=excluded.marital_status,
            children_location=excluded.children_location,health_status=excluded.health_status,notes=excluded.notes
    """, {'elder_id': elder_id, **details})
    if any(k in payload for k in ('access_info', 'mobility_level', 'communication_pref',
                                  'preferred_worker_gender', 'safety_risks', 'preferred_worker_id', 'handover_note')):
        save_visit_brief(db, elder_id, payload)
    elif not db.execute('SELECT 1 FROM elder_visit_brief WHERE elder_id=?', (elder_id,)).fetchone():
        db.execute('INSERT INTO elder_visit_brief(elder_id) VALUES(?)', (elder_id,))
    return {'id': elder_id}


def change_password(db, user, payload):
    password = confirmed_password(payload)
    current = verify_current_password(db, user, payload)
    if password == current:
        raise ApiError(400, '新密码须与当前密码不同。')
    replace_password(db, user['id'], password)


def integer(payload, key):
    value = payload.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ApiError(400, '请核对所选项目。')
    return value


def service_duration(payload, default=1):
    if 'duration_hours' not in payload:
        return default
    hours = integer(payload, 'duration_hours')
    if hours not in (1, 2, 3):
        raise ApiError(400, '请选择 1 至 3 小时的服务时长。')
    return hours


def scope(user, alias='o'):
    if user['role'] == 'elder':
        return f'{alias}.elder_id = (SELECT id FROM elders WHERE user_id = ?)', (user['id'],)
    if user['role'] == 'family':
        return (
            f"({alias}.requester_id = ? OR EXISTS("
            f"SELECT 1 FROM elder_access ea WHERE ea.user_id = ? AND ea.elder_id = {alias}.elder_id "
            f"AND (ea.consent_status='active' OR (ea.consent_status='pending_verify' AND ea.can_book=1))))"
        ), (user['id'], user['id'])
    if user['role'] == 'worker':
        return f'{alias}.worker_id = ?', (user['id'],)
    return '1=1', ()


ORDER_SELECT = f"""
SELECT o.*, e.name AS elder_name, e.address, e.zone AS elder_zone,
       NULLIF(trim(ep.full_name),'') AS elder_full_name,
       {team.DISPATCH_DUE} AS dispatch_due,
       (SELECT u.name FROM order_events oe JOIN users u ON u.id=oe.actor_id
          WHERE oe.order_id=o.id AND u.role='admin' ORDER BY oe.id DESC LIMIT 1) AS latest_admin,
       (SELECT u.name FROM order_events oe JOIN users u ON u.id=oe.actor_id
          WHERE oe.order_id=o.id AND oe.action IN ('assign','reassign','claim','reschedule')
          ORDER BY oe.id DESC LIMIT 1) AS schedule_actor,
       COALESCE(NULLIF(o.custom_service_name,''),s.name) AS service_name,
       s.scope_included, s.scope_excluded, s.coverage_type, s.price_hint,
       s.duration_min, s.required_tools, s.required_skill,
       w.name AS worker_name, rq.name AS requester_name,
       v.outcome, v.detail AS visit_detail, v.pending_items,
       v.recorded_at AS visit_recorded_at
FROM orders o
JOIN elders e ON e.id=o.elder_id
LEFT JOIN elder_profiles ep ON ep.elder_id=e.id
JOIN services s ON s.id=o.service_id
JOIN users rq ON rq.id=o.requester_id
LEFT JOIN users w ON w.id=o.worker_id
LEFT JOIN visits v ON v.order_id=o.id
"""


def order_details(db, user, oid):
    allowed, args = scope(user)
    order = db.execute(f'{ORDER_SELECT} WHERE o.id=? AND {allowed}', (oid, *args)).fetchone()
    if order is None:
        raise ApiError(404, '未找到可查看的服务单。')
    item = dict(order)
    if user['role'] == 'worker':
        item.pop('elder_full_name', None)
    active_visit_stage = item['status'] in {'assigned', 'accepted'} or (
        item['status'] == 'submitted' and item['outcome'] is None
    )
    if user['role'] == 'worker':
        if not active_visit_stage:
            item['address'] = ''
            item['visit_brief'] = None
        else:
            brief = get_visit_brief(db, item['elder_id'])
            # Minimum-necessary safety card for worker (excludes PII & private notes)
            item['visit_brief'] = {
                'access_info': brief['access_info'],
                'mobility_level': brief['mobility_level'],
                'communication_pref': brief['communication_pref'],
                'safety_risks': brief['safety_risks'],
                'handover_note': brief['handover_note'],
                'zone': brief['zone'],
            } if brief else None
        item['note'] = ''
    else:
        item['visit_brief'] = get_visit_brief(db, item['elder_id'])
        if user['role'] == 'family':
            consent = db.execute('SELECT consent_status,can_view_health FROM elder_access WHERE user_id=? AND elder_id=?',(user['id'],item['elder_id'])).fetchone()
            if consent is not None and (consent['consent_status'] not in ('active','pending_verify') or not consent['can_view_health']):
                item['visit_brief'] = None
            if consent is not None and consent['consent_status'] in ('pending_elder','revoked'):
                item['address'] = ''

    if not active_visit_code(item):
        item['visit_code'] = ''

    item['arrival'] = next(iter(ops.rows(db,"""SELECT a.checked,a.method,u.name FROM arrival_checks a
        JOIN users u ON a.actor=u.id WHERE a.order_id=?""",(oid,))),None)
    item['quiet_warning'] = ops.quiet_warning(db,item['elder_id'],item['slot']) if item['visit_brief'] else ''
    item['cards'] = ops.rows(db,"""SELECT id,kind,description,cents,accepted_by,length(receipt)>0 AS photo,
        id IN (SELECT card_id FROM disputed_expenses) AS disputed
        FROM expense_cards WHERE order_id=? AND worker_id=? ORDER BY id""",(oid,item['worker_id'])) if (
            user['role']=='worker' or ops.authorized(db,user,item['elder_id'])) else []
    item['deliverables'] = [dict(r) for r in db.execute(
        'SELECT id, title, status, note FROM order_deliverables WHERE order_id=? ORDER BY id',
        (oid,),
    )]
    item['events'] = [dict(row) for row in db.execute("""
        SELECT e.action, e.old_status, e.new_status, e.note, e.happened_at,
               CASE WHEN e.action='expire' THEN '系统' ELSE u.name END AS actor_name, u.role AS actor_role
        FROM order_events e JOIN users u ON u.id=e.actor_id
        WHERE e.order_id=? ORDER BY e.id DESC
    """, (oid,))]
    if user['role'] == 'worker':
        for event in item['events']:
            if event['action']!='expire':
                event['note'] = ''
    if user['role'] in {'elder', 'family', 'admin'}:
        review = db.execute(
            'SELECT rating, comment, created_at, source, reviewer_role FROM service_feedback WHERE order_id=?',
            (oid,),
        ).fetchone()
        item['review'] = dict(review) if review else None
        item['can_review'] = user['role'] in RESIDENT_ROLES and review is None and reviewable(item)
        item['can_reopen'] = item['status'] == 'closed' and (
            item['outcome'] in ('partial', 'failed') or user['role'] in ('elder', 'admin')
        )
        item['can_complain'] = user['role'] in RESIDENT_ROLES
        item['can_edit_unfulfilled'] = (
            user['role'] in RESIDENT_ROLES and item['outcome']=='failed'
            and ops.authorized(db,user,item['elder_id'])
        )
    if user['role'] == 'admin' and item['status'] == 'approved':
        posted = team.open_dispatch(db, oid)
        item['team_dispatch'] = dict(posted) if posted else None
    if user['role'] == 'admin' and item['status'] in {'approved', 'assigned'}:
        item['dispatch_candidates'] = dispatch_recommendations(db, oid)

    item['actions'] = [
        {
            'key': key,
            'label': (
                '确认结束' if key == 'confirm' and item['outcome'] == 'failed'
                else '确认（留有待办）' if key == 'confirm' and item['outcome'] == 'partial'
                else entry[3]
            ),
        }
        for key, entry in ACTIONS.items()
        if user['role'] in entry[0] and item['status'] in entry[1]
        and (key != 'visit' or (item['status'] == 'submitted' and item['outcome'] is None))
    ]
    if item['status']=='accepted' and not item['arrival']:
        item['actions'] = [a for a in item['actions'] if a['key']!='start']
        if item['visit_code'] and ops.authorized(db,user,item['elder_id']):
            item['actions'].insert(0,dict(key='arrival',label='确认到场'))
    if can_reschedule(user, item):
        item['actions'].append({'key': 'reschedule', 'label': '改约'})
    item['source_channel_label'] = CHANNELS.get(item['source_channel'], item['source_channel'])
    item['priority_label'] = PRIORITIES.get(item['priority'], item['priority'])
    return item


def log_event(db, oid, actor, action, old, new, note=''):
    db.execute(
        'INSERT INTO order_events(order_id,actor_id,action,old_status,new_status,note) VALUES(?,?,?,?,?,?)',
        (oid, actor, action, old, new, note),
    )


def expire_overdue_visits(path):
    """Record missed dispatched visits once while retaining the original order."""
    cutoff = (datetime.now(LOCAL_TIME) - timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M')
    candidates = """SELECT o.id, o.status, o.worker_id FROM orders o
        WHERE o.status IN ('assigned','accepted') AND o.slot<=?
          AND NOT EXISTS(SELECT 1 FROM arrival_checks WHERE order_id=o.id)
          AND NOT EXISTS(SELECT 1 FROM visits WHERE order_id=o.id)"""
    with database(path) as db:
        if db.execute(candidates + ' LIMIT 1', (cutoff,)).fetchone() is None:
            return False
    with database(path, write=True) as db:
        due = db.execute(candidates, (cutoff,)).fetchall()
        for order in due:
            oid = order['id']
            note = '超过预约时间 1 小时，未确认到场，核验码已失效。'
            db.execute("""UPDATE orders SET status='closed',visit_code='',
                updated_at=strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id=?""", (oid,))
            db.execute("""INSERT INTO visits(order_id,worker_id,outcome,detail)
                VALUES(?,?,'failed',?)""", (oid, order['worker_id'], note))
            log_event(db, oid, order['worker_id'], 'expire', order['status'], 'closed', note)
        return bool(due)


def active_visit_code(order):
    cutoff = (datetime.now(LOCAL_TIME) - timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M')
    return order['status'] in {'assigned','accepted','submitted'} and not order['outcome'] and order['slot'] > cutoff


def validate_slot(slot):
    try:
        scheduled = datetime.strptime(slot, '%Y-%m-%dT%H:%M').replace(tzinfo=LOCAL_TIME)
    except ValueError:
        raise ApiError(400, '请选择有效服务时间。')
    now = datetime.now(LOCAL_TIME)
    if (scheduled.strftime('%Y-%m-%dT%H:%M') != slot or scheduled.minute != 0 or
            not 8 <= scheduled.hour <= 17 or not now < scheduled <= now + timedelta(days=30)):
        raise ApiError(400, '请选择未来30天内08:00至17:00的整点。')


def create_order(db, user, payload):
    if user['role'] not in ('elder', 'family', 'admin'):
        raise ApiError(403, '当前角色无法提交申请。')
    service_id = integer(payload, 'service_id')
    slot = validated_string(payload, 'slot', 16, True)
    note = validated_string(payload, 'note', 180)
    validate_slot(slot)

    if user['role'] == 'elder':
        row = db.execute('SELECT id FROM elders WHERE user_id=?', (user['id'],)).fetchone()
        if not row:
            raise ApiError(404, '未找到您的服务档案。')
        elder_id = row['id']
        source_channel = 'elder_web'
        priority = payload.get('priority', 'normal')
        if priority not in ('normal', 'high'):
            priority = 'normal'
        assessment_basis = ''
        offline_ref = ''
        initial_status = 'pending'
    elif user['role'] == 'family':
        elder_id = integer(payload, 'elder_id')
        acc = db.execute(
            'SELECT consent_status, can_book FROM elder_access WHERE user_id=? AND elder_id=?',
            (user['id'], elder_id),
        ).fetchone()
        if not acc:
            raise ApiError(403, '该服务对象不在账号授权范围。')
        if acc['consent_status'] == 'pending_elder':
            raise ApiError(403, '该老人尚未确认您的代办授权，请老人本人登录后确认。')
        if acc['consent_status'] == 'pending_verify' and not acc['can_book']:
            raise ApiError(403, '请等待社区管理员核验授权凭证后再预约。')
        if acc['consent_status'] == 'revoked' or not acc['can_book']:
            raise ApiError(403, '老人已撤回或关闭您的代约权限。')
        source_channel = 'family_web'
        priority = payload.get('priority', 'normal')
        if priority not in ('normal', 'high'):
            priority = 'normal'
        assessment_basis = ''
        offline_ref = ''
        initial_status = 'pending'
    else:
        # Admin omni-channel proxy booking (P1 #6)
        elder_id = integer(payload, 'elder_id')
        if not db.execute('SELECT 1 FROM elders WHERE id=?', (elder_id,)).fetchone():
            raise ApiError(404, '服务对象不存在。')
        source_channel = validated_string(payload, 'source_channel', 20) or 'phone'
        if source_channel not in ('phone', 'window', 'home_visit'):
            raise ApiError(400, '代录渠道无效。')
        priority = validated_string(payload, 'priority', 12) or 'normal'
        if priority not in PRIORITIES:
            raise ApiError(400, '优先级无效。')
        assessment_basis = validated_string(payload, 'assessment_basis', 200)
        offline_ref = validated_string(payload, 'offline_ref', 40)
        initial_status = 'approved' if payload.get('auto_approve') else 'pending'

    service = db.execute('SELECT name FROM services WHERE id=?', (service_id,)).fetchone()
    if not service:
        raise ApiError(400, '服务项目不存在。')
    duration_hours = service_duration(payload)
    custom_name = custom_detail = ''
    if service['name'] == CUSTOM_SERVICE:
        custom_name = validated_string(payload, 'custom_service_name', 40)
        if not custom_name:
            raise ApiError(400, '请填写自定义服务名称。')
        if not note:
            raise ApiError(400, '选择“其它”时请填写备注。')
        custom_detail = validated_string(payload, 'custom_service_detail', 240)
    try:
        oid = db.execute("""
            INSERT INTO orders(
                elder_id,requester_id,requester_role,service_id,slot,note,
                custom_service_name,custom_service_detail,status,
                source_channel,priority,assessment_basis,offline_ref,duration_hours
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (
            elder_id, user['id'], user['role'], service_id, slot, note,
            custom_name, custom_detail, initial_status,
            source_channel, priority, assessment_basis, offline_ref, duration_hours,
        )).lastrowid
    except sqlite3.IntegrityError:
        raise ApiError(409, '该服务对象在所选时段已有服务单。')
    seed_deliverables_for_order(db, oid, service_id, custom_name)
    channel_note = f"{CHANNELS.get(source_channel, source_channel)}" + (f"（线下单号 {offline_ref}）" if offline_ref else '')
    log_event(db, oid, user['id'], 'create', None, 'pending', channel_note if user['role'] == 'admin' else '')
    if initial_status == 'approved':
        log_event(db, oid, user['id'], 'approve', 'pending', 'approved', assessment_basis or '受理窗口直接核验通过')
    return order_details(db, user, oid)


def can_reschedule(user, order):
    if user['role'] == 'admin':
        return order['status'] in {'pending', 'approved', 'assigned'}
    return user['role'] in RESIDENT_ROLES and order['status'] in {'pending', 'approved'}


def reschedule_order(db, user, oid, payload):
    if user['role'] not in {'elder', 'family', 'admin'}:
        raise ApiError(403, '当前角色不能改约。')
    order = order_details(db, user, oid)
    if not can_reschedule(user, order):
        raise ApiError(409, '当前服务单状态不支持改约，请通过沟通中心联系管理员或使用“今日不便上门”。')
    slot = validated_string(payload, 'slot', 16, True)
    validate_slot(slot)
    if slot == order['slot']:
        raise ApiError(400, '请选择与原预约不同的时段。')
    note = validated_string(payload, 'note', 160, True)
    try:
        db.execute("""UPDATE orders SET slot=?,
            updated_at=strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id=?""", (slot, oid))
    except sqlite3.IntegrityError:
        raise ApiError(409, '新时段与服务对象或服务人员的已有预约冲突。')
    if order['plan_id']:
        origin = db.execute('SELECT original FROM plan_changes WHERE plan_id=? AND replacement=?',
                            (order['plan_id'],order['slot'])).fetchone()
        db.execute('INSERT OR REPLACE INTO plan_changes VALUES(?,?,?)',
                   (order['plan_id'],origin[0] if origin else order['slot'],slot))
    old_slot = order['slot'].replace('T', ' ')
    new_slot = slot.replace('T', ' ')
    team.resolve_dispatch(db, oid, user['id'], 'closed')
    log_event(db, oid, user['id'], 'reschedule', order['status'], order['status'],
              f'{old_slot} 改为 {new_slot}。{note}')
    return order_details(db, user, oid)


def reopen_order(db, user, oid, payload):
    if user['role'] not in {'elder', 'family', 'admin'}:
        raise ApiError(403, '当前角色不能发起复核重开。')
    original = order_details(db, user, oid)
    resubmitting = original['outcome'] == 'failed' and payload.get('edit') is True
    if original['status'] != 'closed' and not (resubmitting and original['status']=='submitted'):
        raise ApiError(409, '仅已结束的服务单支持复核重开续办。')
    slot = validated_string(payload, 'slot', 16, True)
    validate_slot(slot)
    service_id = original['service_id']
    custom_name, custom_detail = original['custom_service_name'], original['custom_service_detail']
    if resubmitting:
        if not ops.authorized(db,user,original['elder_id']):
            raise ApiError(403, '当前账号无权为该服务对象提交预约。')
        service_id = integer(payload, 'service_id')
        service = db.execute('SELECT name FROM services WHERE id=?', (service_id,)).fetchone()
        if service is None:
            raise ApiError(400, '服务项目不存在。')
        custom_name = validated_string(payload, 'custom_service_name', 40, True) if service['name']==CUSTOM_SERVICE else ''
        custom_detail = validated_string(payload, 'custom_service_detail', 240) if custom_name else ''
        if db.execute("""SELECT 1 FROM orders WHERE parent_order_id=?
                    AND status NOT IN ('closed','cancelled','rejected')""", (oid,)).fetchone():
            raise ApiError(409, '已存在办理中的改约单，请在预约记录中查看。')
    duration_hours = service_duration(payload, original['duration_hours'])
    reason = validated_string(payload, 'note', 180, not resubmitting or bool(custom_name))
    pending_text = original.get('pending_items') or ''
    full_note = f"续办/重开自 YL-{oid:04d}：{reason}" + (f"（原遗留：{pending_text}）" if pending_text else '')
    try:
        new_oid = db.execute("""
            INSERT INTO orders(
                elder_id, requester_id, requester_role, service_id, slot, note,
                custom_service_name, custom_service_detail, status,
                source_channel, priority, parent_order_id, duration_hours
            ) VALUES (?,?,?,?,?,?,?,?,'pending',?,'high',?,?)
        """, (
            original['elder_id'], user['id'], user['role'], service_id, slot, reason if resubmitting else full_note[:180],
            custom_name, custom_detail,
            'elder_web' if user['role'] == 'elder' else ('family_web' if user['role'] == 'family' else 'phone'),
            oid, duration_hours,
        )).lastrowid
    except sqlite3.IntegrityError:
        raise ApiError(409, '该服务对象在所选续办时段已有服务单，请换一个时段。')
    incomplete = [d['title'] for d in original['deliverables'] if d['status'] != 'done']
    if incomplete and not resubmitting:
        for title in incomplete:
            db.execute("INSERT INTO order_deliverables(order_id, title, status, note) VALUES(?, ?, 'pending', '续办未完成项')",
                       (new_oid, title))
    else:
        seed_deliverables_for_order(db, new_oid, service_id, custom_name)
    db.execute('UPDATE orders SET reopen_count=reopen_count+1 WHERE id=?', (oid,))
    log_event(db, oid, user['id'], 'reopen', original['status'], original['status'], f'已发起续办单 YL-{new_oid:04d}：{reason}')
    log_event(db, new_oid, user['id'], 'create', None, 'pending', f'由 YL-{oid:04d} 复核重开生成')
    return order_details(db, user, new_oid)


def transition(db, user, oid, action, payload, *, from_team=False):
    if action in ('arrival','card'):
        order = order_details(db,user,oid)
        if action=='card':
            return ops.expense(db,user,order,payload)
        ops.require(ops.authorized(db,user,order['elder_id']))
        ops.require(order['status']=='accepted' and not order['arrival'],'请刷新并核对接单状态。',409)
        ops.require(order['visit_code'] and payload.get('visit_code')==order['visit_code'],'来访码不匹配，请暂停并联系社区核实。',409)
        admin = user['role']=='admin'
        method = payload.get('method') if admin else '住户核对'
        ops.require(method in ('电话核实','纸质签收') if admin else True,'请选择核实方式。',400)
        db.execute('INSERT INTO arrival_checks(order_id,actor,method,note) VALUES(?,?,?,?)',
                   (oid,user['id'],method,validated_string(payload,'note',240,admin)))
        return order_details(db,user,oid)
    command = ACTIONS.get(action)
    if command is None:
        raise ApiError(400, '未知的处理操作。')
    claiming = action == 'assign' and from_team and user['role'] == 'worker'
    if not claiming and user['role'] not in command[0]:
        raise ApiError(403, '当前角色无法执行该操作。')
    dispatch = team.open_dispatch(db, oid) if action == 'assign' else None
    if claiming and (not dispatch or dispatch['due']):
        raise ApiError(409, '该服务单已被领取或已转入人工派单。')
    if dispatch and not claiming and not dispatch['due']:
        raise ApiError(409, '该服务单正在群聊中等候自愿接单，请到截止时间后再人工派单。')
    item = db.execute('SELECT * FROM orders WHERE id=?', (oid,)).fetchone() if claiming else order_details(db, user, oid)
    if item is None:
        raise ApiError(404, '未找到服务单。')
    if dispatch and item['slot'] <= datetime.now(LOCAL_TIME).strftime('%Y-%m-%dT%H:%M'):
        raise ApiError(409, '预约时间已过，请先改约。')
    old, new = item['status'], 'accepted' if claiming else command[2]
    no_show = action=='visit' and old=='accepted' and payload.get('outcome')=='failed'
    if no_show:
        if item['arrival']:
            raise ApiError(409,'该单已确认到场，请按实际情况记录。')
        payload = {**payload,'flags':['无人应门']}
    if old not in command[1] and not no_show:
        raise ApiError(409, '服务单状态已变化，请刷新后处理。')
    note = validated_string(payload, 'note', 240, action in {'reject', 'reassign', 'decline', 'elder_decline', 'visit'})
    reassignment_plan = validated_string(payload, 'reassignment_plan', 200)
    worker_id = item['worker_id']
    visit_code = item['visit_code']
    confirmed_by_role = item['confirmed_by_role']
    if action=='start' and not item['arrival']:
        raise ApiError(409,'需老人、家属或社区核实到场后才能开始服务。')
    if action in ('assign','reassign','decline','elder_decline','cancel'):
        db.execute('DELETE FROM arrival_checks WHERE order_id=?',(oid,))

    if action in {'assign', 'reassign'}:
        worker_id = user['id'] if claiming else integer(payload, 'worker_id')
        if worker_id == item['worker_id']:
            raise ApiError(400, '请选择另一名服务人员。')
        if not db.execute("SELECT 1 FROM users WHERE id=? AND role='worker'", (worker_id,)).fetchone():
            raise ApiError(400, '请选择有效服务人员。')
        candidates = {c['id']: c for c in dispatch_recommendations(db, oid)}
        chosen = candidates.get(worker_id)
        if not chosen or chosen['same_slot_conflict']:
            raise ApiError(409,'服务人员时段冲突或不可派单。')
        if chosen['attendance_status'] in ('leave', 'absent'):
            raise ApiError(409, '该服务人员在预约日已登记请假或缺勤。')
        if not chosen['skill_match']:
            raise ApiError(
                409,
                f"「{chosen['name']}」缺少该服务所需技能「{chosen['required_skill']}」，请改选具备该技能的人员。",
            )
        if chosen['override_required']:
            if claiming:
                raise ApiError(409, '该时段有排班提示，请先联系管理员协调。')
            if payload.get('force_override') is not True or not note:
                raise ApiError(409,'请先核实排班提示，勾选确认并填写协调原因。')
            note = '已协调：' + note
        visit_code = generate_visit_code(db)
        if action == 'reassign' and reassignment_plan:
            note = f"{note}｜替代方案：{reassignment_plan}" if note else reassignment_plan
    if action in {'decline', 'elder_decline'}:
        worker_id = None
        visit_code = ''
    if action in {'cancel', 'reject'} and item['plan_id']:
        origin=db.execute('SELECT original FROM plan_changes WHERE plan_id=? AND replacement=?',
                          (item['plan_id'],item['slot'])).fetchone()
        db.execute('INSERT OR REPLACE INTO plan_changes VALUES(?,?,?)',
                   (item['plan_id'],origin[0] if origin else item['slot'],''))
    if action in {'cancel', 'reject'}:
        visit_code = ''
    if action == 'visit':
        if item['outcome'] is not None:
            raise ApiError(409, '该服务单已登记履约结果。')
        outcome = payload.get('outcome')
        if outcome not in OUTCOMES:
            raise ApiError(400, '请选择履约结果。')
        pending_items = validated_string(payload, 'pending_items', 240, outcome == 'partial')
        deliverables = payload.get('deliverables')
        if isinstance(deliverables, list):
            for entry in deliverables:
                if not isinstance(entry, dict):
                    continue
                did = entry.get('id')
                dstatus = entry.get('status')
                dnote = str(entry.get('note', '')).strip()[:120]
                if isinstance(did, int) and dstatus in ('pending', 'done', 'incomplete'):
                    db.execute(
                        'UPDATE order_deliverables SET status=?, note=? WHERE id=? AND order_id=?',
                        (dstatus, dnote, did, oid),
                    )
        elif outcome == 'completed':
            db.execute("UPDATE order_deliverables SET status='done' WHERE order_id=? AND status='pending'", (oid,))
        db.execute(
            'INSERT INTO visits(order_id,worker_id,outcome,detail,pending_items) VALUES (?,?,?,?,?)',
            (oid, user['id'], outcome, note, pending_items),
        )
        ops.record_observation(db,oid,payload)
        handover_note = validated_string(payload, 'handover_note', 300)
        if handover_note:
            update_handover_note(db, item['elder_id'], handover_note)
        note = ''
    if action == 'confirm':
        confirmed_by_role = user['role']
        visit_code = ''
        if item['outcome'] is None:
            db.execute("UPDATE order_deliverables SET status='done' WHERE order_id=? AND status='pending'", (oid,))
            db.execute(
                "INSERT INTO visits(order_id,worker_id,outcome,detail,pending_items) VALUES (?,?,'completed',?,'')",
                (oid, worker_id, f"{ROLE_TAGS.get(user['role'], '居民')}确认服务完成。"),
            )
    try:
        db.execute("""UPDATE orders SET status=?, worker_id=?, visit_code=?,
                   reassignment_plan=CASE WHEN ?<>'' THEN ? ELSE reassignment_plan END,
                   confirmed_by_role=?,
                   updated_at=strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id=?""",
                   (new, worker_id, visit_code, reassignment_plan, reassignment_plan, confirmed_by_role, oid))
    except sqlite3.IntegrityError:
        raise ApiError(409, '该服务人员在所选时段已有服务单。')
    if action in ('assign', 'cancel', 'reject'):
        team.resolve_dispatch(db, oid, user['id'], 'claimed' if claiming else 'direct' if action == 'assign' else 'closed')
    log_event(db, oid, user['id'], 'claim' if claiming else action, old, new, note)
    return {'id': oid} if action == 'decline' else order_details(db, user, oid)


def reviewable(order):
    return order['status'] == 'closed' and order['outcome'] in ('completed', 'partial')


def submit_feedback(db, user, oid, payload):
    if user['role'] not in RESIDENT_ROLES:
        raise ApiError(403, '仅老人本人或授权家属可以提交评价。')
    order = order_details(db, user, oid)
    if not reviewable(order):
        raise ApiError(409, '服务确认完成后才能评价。')
    if order['review']:
        raise ApiError(409, '该服务单已提交评价。')
    rating = integer(payload, 'rating')
    if rating > 5:
        raise ApiError(400, '请选择 1 至 5 分。')
    comment = validated_string(payload, 'comment', 500)
    db.execute("""
        INSERT INTO service_feedback(order_id,rating,comment,source,reviewer_role,recorder_id)
        VALUES(?,?,?,'online',?,?)
    """, (oid, rating, comment, user['role'], user['id']))
    return order_details(db, user, oid)


def admin_record_phone_feedback(db, user, payload):
    if user['role'] != 'admin':
        raise ApiError(403, '只有社区管理员可代录电话回访评价。')
    oid = integer(payload, 'order_id')
    order = db.execute('SELECT id, status FROM orders WHERE id=?', (oid,)).fetchone()
    if not order:
        raise ApiError(404, '未找到对应服务单。')
    if db.execute('SELECT 1 FROM service_feedback WHERE order_id=?', (oid,)).fetchone():
        raise ApiError(409, '该服务单已有评价记录。')
    rating = integer(payload, 'rating')
    if rating > 5:
        raise ApiError(400, '请选择 1 至 5 分。')
    comment = validated_string(payload, 'comment', 500, True)
    reviewer_role = validated_string(payload, 'reviewer_role', 12) or 'elder'
    if reviewer_role not in ('elder', 'family'):
        reviewer_role = 'elder'
    db.execute("""
        INSERT INTO service_feedback(order_id,rating,comment,source,reviewer_role,recorder_id)
        VALUES(?,?,?,'phone_followup',?,?)
    """, (oid, rating, comment, reviewer_role, user['id']))
    return {'order_id': oid, 'source': 'phone_followup'}


def query_value(query, key):
    return query.get(key, [''])[0]


def query_id(query, key):
    value = query_value(query, key)
    if not value:
        return None
    if not value.isascii() or not value.isdecimal() or len(value) > 18 or int(value) < 1:
        raise ApiError(400, '筛选选项无效。')
    return int(value)


def query_date(query, key):
    value = query_value(query, key)
    if not value:
        return ''
    try:
        result = date.fromisoformat(value)
        if result.isoformat() != value:
            raise ValueError()
    except ValueError:
        raise ApiError(400, '请选择有效的预约日期。')
    return value


def page_number(query):
    value = query_id(query, 'page') or 1
    if value > 100000:
        raise ApiError(400, '页码无效。')
    return value


ORDER_SEARCH = (
    "instr(lower(printf('YL-%04d',o.id)),lower(?))>0",
    'instr(o.custom_service_name,?)>0',
    'EXISTS (SELECT 1 FROM services ss WHERE ss.id=o.service_id AND instr(ss.name,?)>0)',
    'EXISTS (SELECT 1 FROM elders ee WHERE ee.id=o.elder_id AND instr(ee.name,?)>0)',
    'EXISTS (SELECT 1 FROM users ww WHERE ww.id=o.worker_id AND instr(ww.name,?)>0)',
)
ORDER_SUMMARY_FIELDS = (
    'id', 'elder_name', 'elder_zone', 'service_name', 'slot', 'status',
    'worker_name', 'worker_id', 'outcome', 'priority', 'source_channel', 'visit_code',
)


def order_filters(query, user, *, search_elder_name=False):
    allowed, bindings = scope(user)
    clauses, args = [allowed], list(bindings)
    start = query_date(query, 'start_date')
    end = query_date(query, 'end_date')
    if start and end and start > end:
        raise ApiError(400, '结束日期应等于或晚于开始日期。')
    if start:
        clauses.append('o.slot >= ?')
        args.append(start + 'T00:00')
    if end:
        clauses.append('o.slot <= ?')
        args.append(end + 'T23:59')
    service = query_id(query, 'service_id')
    if service:
        clauses.append('o.service_id=?')
        args.append(service)
    worker = query_value(query, 'worker_id')
    if worker == 'unassigned':
        clauses.append('o.worker_id IS NULL')
    elif worker:
        clauses.append('o.worker_id=?')
        args.append(query_id(query, 'worker_id'))
    bucket = query_value(query, 'bucket')
    if bucket and bucket not in {'active', 'history'}:
        raise ApiError(400, '服务单范围无效。')
    if bucket:
        clauses.append('o.status ' + ('IN ' if bucket == 'history' else 'NOT IN ') + HISTORY_SQL)
    outcome = query_value(query, 'outcome')
    if outcome and outcome not in OUTCOMES:
        raise ApiError(400, '履约结果筛选无效。')
    if outcome:
        clauses.append('EXISTS(SELECT 1 FROM visits vf WHERE vf.order_id=o.id AND vf.outcome=?)')
        args.append(outcome)
    priority = query_value(query, 'priority')
    if priority:
        if priority not in PRIORITIES:
            raise ApiError(400, '优先级筛选无效。')
        clauses.append('o.priority=?')
        args.append(priority)
    channel = query_value(query, 'source_channel')
    if channel:
        if channel not in CHANNELS:
            raise ApiError(400, '渠道筛选无效。')
        clauses.append('o.source_channel=?')
        args.append(channel)
    keyword = query_value(query, 'keyword').strip()
    if keyword:
        if len(keyword) > 60:
            raise ApiError(400, '搜索词不能超过 60 字。')
        search = ORDER_SEARCH
        if search_elder_name:
            search += ('''EXISTS (SELECT 1 FROM elder_profiles ep
                                  WHERE ep.elder_id=o.elder_id AND instr(ep.full_name,?)>0)''',)
        clauses.append('(' + ' OR '.join(search) + ')')
        args.extend([keyword] * len(search))
    return ' AND '.join(clauses), args


def list_orders(db, user, query):
    resident = user['role'] in RESIDENT_ROLES
    where, args = order_filters(query, user, search_elder_name=resident or user['role'] == 'admin')
    limit = PAGE_SIZE
    state = query_value(query, 'status')
    if state and state not in (*STATUS, 'unfulfilled'):
        raise ApiError(400, '状态筛选无效。')
    page = page_number(query)
    counts = {row['status']: row['qty'] for row in db.execute(
        f'SELECT o.status,COUNT(*) AS qty FROM orders o WHERE {where} GROUP BY o.status', args
    )}
    if state == 'unfulfilled':
        where += " AND v.outcome='failed'"
    elif state:
        where += ' AND o.status=?'
        args.append(state)
    ordering = 'o.id DESC' if query_value(query,'recent') == '1' else "CASE o.priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 ELSE 2 END, o.updated_at DESC, o.id DESC"
    if user['role'] == 'admin' and query_value(query, 'bucket') != 'history':
        ordering = f'CASE WHEN {team.DISPATCH_DUE} THEN 0 ELSE 1 END, CASE WHEN {team.DISPATCH_DUE} THEN o.slot END, {ordering}'
    rows = db.execute(f'''{ORDER_SELECT} WHERE {where}
        ORDER BY {ordering} LIMIT ? OFFSET ?''',
        (*args, limit, (page - 1) * limit),
    ).fetchall()
    threads = {row['id']: [key for key, _ in channels_for(user, row)] for row in rows}
    unread = unread_counts(db, user, [(oid, key) for oid, keys in threads.items() for key in keys])
    orders = []
    for row in rows:
        oid = row['id']
        unread_total = sum(unread.get((oid, key), 0) for key in threads[oid])
        contact = ('dispatch-' if user['role'] == 'admin' else 'visit-') + str(row['worker_id'])
        order = {
            **{key: row[key] for key in ORDER_SUMMARY_FIELDS},
            'unread_messages': unread_total,
            'contact_unread_messages': unread.get((oid, contact), 0),
            'source_channel_label': CHANNELS.get(row['source_channel'], row['source_channel']),
            'priority_label': PRIORITIES.get(row['priority'], row['priority']),
        }
        if not active_visit_code(order):
            order['visit_code'] = ''
        if resident or user['role'] == 'admin':
            order['elder_full_name'] = row['elder_full_name']
        if user['role'] == 'admin':
            order.update(dispatch_due=row['dispatch_due'], latest_admin=row['latest_admin'])
        orders.append(order)
    return {
        'orders': orders, 'counts': counts,
        **page_meta(
            db.execute(f"SELECT count(*) FROM ({ORDER_SELECT} WHERE {where})", args).fetchone()[0]
            if state == 'unfulfilled' else counts.get(state, 0) if state else sum(counts.values()), page
        ),
    }


def today_local():
    return datetime.now(LOCAL_TIME).date().isoformat()


def assistant_answer(db, user, payload):
    question = validated_string(payload, 'question', 400, True)
    previous = validated_string(payload, 'previous', 24)
    role = user['role']
    kind = assistant.intent(question, role, previous)
    if kind in ('dispatch', 'activity') and role not in ('worker', 'admin'):
        kind = 'orders'
    if (kind == 'activity' and role != 'admin') or (kind == 'attendance' and role != 'worker'):
        kind = 'orders'
    if kind == 'complaints' and role not in RESIDENT_ROLES:
        kind = 'orders'

    if kind == 'dispatch':
        queue = team.manual_dispatch_queue(db) if role == 'admin' else team.team_group(db, user, 0)['queue']
        records = [{'title': row['service_name'], 'meta': row['slot'].replace('T', ' ')} for row in queue[:5]]
        label, total = ('待人工派单工单' if role == 'admin' else '待接工单'), len(queue)
        action = 'manual-dispatch-view' if role == 'admin' else 'team-view'
    elif kind == 'activity':
        data = team.admin_activity(db, 1, actor_id=user['id'])
        records = [{'title': row['kind'], 'meta': row['created_at']} for row in data['entries'][:5]]
        label, total, action = '办理记录', data['total'], 'activity-view'
    elif kind == 'attendance':
        day = assistant.order_filter(question).get('start_date', [today_local()])[0]
        row = db.execute('SELECT status FROM worker_attendance WHERE day=? AND worker_id=?',
                         (day, user['id'])).fetchone()
        records = [{'title': team.ATTENDANCE[row['status']], 'meta': day}] if row else []
        label, total, action = '个人考勤', len(records), 'support-view'
    elif kind == 'complaints':
        data = list_complaints(db, user)
        records = [{'title': row['category'], 'meta': row['status_label']} for row in data['complaints'][:5]]
        label, total, action = '投诉记录', data['total'], 'complaints-view'
    else:
        match = assistant.NUM.search(question)
        if match:
            allowed, args = scope(user)
            row = db.execute(f'{ORDER_SELECT} WHERE o.id=? AND {allowed}', (int(match[1]), *args)).fetchone()
            orders = [row] if row else []
            total = len(orders)
        else:
            data = list_orders(db, user, assistant.order_filter(question))
            orders, total = data['orders'][:5], data['total']
        records = [{'id': row['id'], 'title': row['service_name'],
                    'meta': row['slot'].replace('T', ' ') + ' · ' + STATUS.get(row['status'], '')} for row in orders]
        label, action = '服务记录', 'records-view'
    return assistant.response(role, kind, question, records, total, label, action)


def workspace_summary(db, user):
    allowed, args = scope(user)
    today = today_local()
    day_args = (today + 'T00:00', today + 'T23:59')
    statuses = {row['status']: row['total'] for row in db.execute(
        f'SELECT o.status,count(*) AS total FROM orders o WHERE {allowed} GROUP BY o.status', args
    )}
    active = f'{allowed} AND o.status NOT IN {HISTORY_SQL}'
    todays = db.execute(
        f'SELECT count(*) FROM orders o WHERE {active} AND o.slot BETWEEN ? AND ?',
        (*args, *day_args),
    ).fetchone()[0]
    incomplete = db.execute(f'''SELECT count(*) FROM orders o JOIN visits v ON v.order_id=o.id
        WHERE {allowed} AND v.outcome IN ('failed','partial') AND o.status='closed' ''', args).fetchone()[0]
    sort = ("CASE WHEN o.status='submitted' THEN 0 ELSE 1 END" if user['role'] in RESIDENT_ROLES else
            "CASE o.priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 ELSE 2 END, "
            "CASE WHEN o.status IN ('pending','approved','assigned') THEN 0 WHEN o.status='submitted' THEN 1 ELSE 2 END")
    if user['role'] == 'admin':
        sort = f'CASE WHEN {team.DISPATCH_DUE} THEN 0 ELSE 1 END, CASE WHEN {team.DISPATCH_DUE} THEN o.slot END, {sort}'
    rows = db.execute(f"{ORDER_SELECT} WHERE {active} ORDER BY {sort},o.slot,o.id LIMIT 8",args)
    shortcuts = []
    for r in rows:
        item = {field: r[field] for field in ORDER_SUMMARY_FIELDS}
        if not active_visit_code(item):
            item['visit_code'] = ''
        if user['role'] == 'admin':
            item.update(dispatch_due=r['dispatch_due'], latest_admin=r['latest_admin'])
        shortcuts.append(item)
    extra = {}
    if user['role'] == 'elder':
        elder_row = db.execute('SELECT id FROM elders WHERE user_id=?', (user['id'],)).fetchone()
        extra['visits'] = [dict(r) for r in db.execute(f"""SELECT o.id,o.slot,o.visit_code,w.name AS worker_name,s.name AS service_name
            FROM orders o JOIN services s ON o.service_id=s.id JOIN users w ON w.id=o.worker_id
            WHERE {allowed} AND o.status='accepted' AND o.visit_code<>''
              AND o.slot>strftime('%Y-%m-%dT%H:%M','now','+7 hours') ORDER BY o.slot,o.id""",args)]
        extra['pending_consents'] = db.execute(
            "SELECT count(*) FROM elder_access WHERE elder_id=? AND consent_status='pending_elder'",
            (elder_row['id'],),
        ).fetchone()[0] if elder_row else 0
    elif user['role'] == 'worker':
        extra['dispatch_unread'] = team.unread_dispatches(db, user['id'])
    elif user['role'] == 'admin':
        extra['dispatch_due'] = db.execute(f"SELECT count(*) FROM orders o WHERE o.status='approved' AND {team.DISPATCH_DUE}").fetchone()[0]
        extra['open_complaints'] = db.execute(
            "SELECT count(*) FROM complaints WHERE status<>'resolved'"
        ).fetchone()[0]
        extra['pending_verify'] = db.execute(
            "SELECT count(*) FROM elder_access WHERE consent_status='pending_verify'"
        ).fetchone()[0]
    return {'today': today, 'today_total': todays, 'counts': statuses, 'incomplete': incomplete, 'queue': shortcuts, **extra}


def day_schedule(db, user, query):
    if user['role'] not in {'admin', 'worker'}:
        raise ApiError(403, '此页面仅供管理员和服务人员使用。')
    day = query_date(query, 'day') or today_local()
    allowed, args = scope(user)
    selected = query_id(query, 'worker_id')
    if selected and user['role'] == 'admin':
        allowed += ' AND (o.worker_id=? OR o.worker_id IS NULL)'
        args = (*args, selected)
    rows = db.execute(f'''{ORDER_SELECT} WHERE {allowed} AND o.slot BETWEEN ? AND ?
        AND o.status NOT IN ('rejected','cancelled') ORDER BY o.slot,o.id''',
        (*args, day + 'T00:00', day + 'T23:59'))
    return {
        'day': day, 'today': today_local(),
        'nearby':ops.rows(db,f"""SELECT substr(slot,1,10) AS day,count(*) AS n FROM orders o WHERE {allowed}
            AND o.slot>=? AND o.status NOT IN ('cancelled','rejected','closed') GROUP BY 1 ORDER BY 1 LIMIT 6""",(*args,today_local())) ,
        'orders': [{**{field: r[field] for field in ORDER_SUMMARY_FIELDS},
                    'schedule_actor': r['schedule_actor']} for r in rows],
    }


def list_feedback(db, query):
    service = query_id(query, 'service_id')
    worker = query_id(query, 'worker_id')
    rating = query_value(query, 'rating')
    followup = query_value(query, 'followup')
    source = query_value(query, 'source')
    if rating not in ('', 'low', '1', '2', '3', '4', '5'):
        raise ApiError(400, '评分筛选无效。')
    if followup and followup not in FOLLOWUP_STATUS:
        raise ApiError(400, '跟进状态无效。')
    if source and source not in ('online', 'phone_followup'):
        raise ApiError(400, '评价来源筛选无效。')
    filters, args = [], []
    for value, condition in (
        (service, 'o.service_id=?'), (worker, 'o.worker_id=?'),
        (followup, 'f.followup_status=?'), (source, 'f.source=?'),
    ):
        if value:
            filters.append(condition)
            args.append(value)
    if rating == 'low':
        filters.append('f.rating<=3')
    elif rating:
        filters.append('f.rating=?')
        args.append(int(rating))
    where = ' WHERE ' + ' AND '.join(filters) if filters else ''
    joined = '''FROM service_feedback f JOIN orders o ON o.id=f.order_id
                JOIN services s ON s.id=o.service_id LEFT JOIN users w ON w.id=o.worker_id'''
    counts = dict(db.execute(f'''SELECT COUNT(*) AS total, ROUND(AVG(f.rating), 1) AS average,
             COUNT(CASE WHEN f.rating<=3 THEN 1 END) AS low_count,
             COUNT(CASE WHEN f.followup_status!='resolved' THEN 1 END) AS open_count,
             COUNT(CASE WHEN f.source='phone_followup' THEN 1 END) AS phone_count
             {joined}{where}''', args).fetchone())
    page = page_number(query)
    rows = db.execute(f'''SELECT f.*, COALESCE(NULLIF(o.custom_service_name,''),s.name) AS service_name,
            COALESCE(w.name,'未派单') AS worker_name, o.slot,
            (SELECT name FROM users WHERE id=f.recorder_id) AS recorder_name,
            (SELECT u.name FROM admin_activity a JOIN users u ON u.id=a.actor_id
                WHERE a.kind='服务反馈跟进' AND a.subject=CAST(f.order_id AS TEXT)
                ORDER BY a.id DESC LIMIT 1) AS followup_by
            {joined}{where} ORDER BY f.created_at DESC,f.order_id DESC LIMIT ? OFFSET ?''',
            (*args, PAGE_SIZE, (page - 1) * PAGE_SIZE))
    unreviewed = [dict(r) for r in db.execute("""
        SELECT o.id, e.name AS elder_name, COALESCE(NULLIF(o.custom_service_name,''),s.name) AS service_name,
               o.slot, o.status, COALESCE(v.outcome,'') AS outcome
        FROM orders o JOIN elders e ON e.id=o.elder_id JOIN services s ON s.id=o.service_id
        LEFT JOIN visits v ON v.order_id=o.id
        LEFT JOIN service_feedback f ON f.order_id=o.id
        WHERE f.order_id IS NULL AND o.status IN ('closed','cancelled','rejected')
        ORDER BY o.updated_at DESC LIMIT 20
    """)]
    return {'reviews': [dict(row) for row in rows], 'unreviewed_orders': unreviewed, **counts, **page_meta(counts['total'], page)}


def update_followup(db, oid, payload):
    status = validated_string(payload, 'status', 12, True)
    if status not in FOLLOWUP_STATUS:
        raise ApiError(400, '请选择有效的跟进状态。')
    note = validated_string(payload, 'note', 500)
    result = db.execute('''UPDATE service_feedback
        SET followup_status=?, followup_note=?, followed_at=strftime('%Y-%m-%dT%H:%M:%SZ','now')
        WHERE order_id=?''', (status, note, oid))
    if not result.rowcount:
        raise ApiError(404, '未找到该服务单的评价。')
    return {'order_id': oid}


class ServiceServer(ThreadingHTTPServer):
    def __init__(self, address, db_path):
        super().__init__(address, Handler)
        self.db_path = db_path
        self.sessions = {}
        self.session_lock = threading.Lock()
        self.reset_attempts = deque()
        self.verify_attempts = deque()

    def limit_visit_verification(self):
        now = time.monotonic()
        with self.session_lock:
            while self.verify_attempts and self.verify_attempts[0] <= now - 60:
                self.verify_attempts.popleft()
            if len(self.verify_attempts) >= 15:
                raise ApiError(429, '核验次数过多，请稍后重试。')
            self.verify_attempts.append(now)

    def limit_password_resets(self):
        now = time.monotonic()
        with self.session_lock:
            while self.reset_attempts and self.reset_attempts[0] <= now - 60:
                self.reset_attempts.popleft()
            if len(self.reset_attempts) >= 12:
                raise ApiError(429, '重置请求过于频繁，请稍后再试。')
            self.reset_attempts.append(now)


class Handler(BaseHTTPRequestHandler):
    def send_payload(self, status, payload, content_type, cookie=None):
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(payload)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        is_avatar = urlsplit(self.path).path == '/avatars/stage.html'
        script_policy = "'unsafe-eval'" if is_avatar else "'wasm-unsafe-eval'"
        frame_policy = "'self'" if is_avatar else "'none'"
        self.send_header(
            'Content-Security-Policy',
            f"default-src 'self'; script-src 'self' {script_policy}; img-src 'self' blob: data:; media-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors {frame_policy}",
        )
        if cookie:
            self.send_header('Set-Cookie', cookie)
        self.end_headers()
        self.wfile.write(payload)

    def send_json(self, data, status=200, cookie=None):
        self.send_payload(status, json.dumps(data, ensure_ascii=False).encode(), 'application/json; charset=utf-8', cookie)

    def token(self):
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get('Cookie', ''))
        except CookieError:
            return None
        return cookie['elder_session'].value if 'elder_session' in cookie else None

    def current_user(self, db):
        token = self.token()
        with self.server.session_lock:
            session = self.server.sessions.get(token)
            if session and session[1] < time.monotonic():
                self.server.sessions.pop(token, None)
                session = None
        if session:
            return db.execute(
                'SELECT id,username,name,role FROM users WHERE id=? AND salt=?',
                (session[0], session[2]),
            ).fetchone()
        return None

    def json_input(self, limit=8192):
        if self.headers.get_content_type() != 'application/json':
            raise ApiError(415, '请求格式须为 JSON。')
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= limit:
                raise ValueError()
            payload = json.loads(self.rfile.read(size))
        except (ValueError, UnicodeError):
            raise ApiError(400, '请求格式无效。')
        if not isinstance(payload, dict):
            raise ApiError(400, '请求格式无效。')
        return payload

    def do_GET(self):
        self.route('GET')

    def do_POST(self):
        self.route('POST')

    def route(self, method):
        url = urlsplit(self.path)
        path = url.path
        try:
            if method == 'GET' and re.fullmatch(r'/avatars/(?:haru|hiyori|vendor)/[A-Za-z0-9_./-]+', path):
                parts = path.split('/')[2:]
                if all(part not in ('', '.', '..') for part in parts):
                    file = BASE / 'web' / 'avatars' / Path(*parts)
                    mime = {'.png': 'image/png', '.js': 'text/javascript', '.json': 'application/json',
                            '.moc3': 'application/octet-stream'}.get(file.suffix)
                    if mime and file.is_file():
                        self.send_payload(200, file.read_bytes(), mime)
                        return
                raise ApiError(404, '没有找到该形象资源。')
            assets = {
                '/': ('index.html', 'text/html'),
                '/style.css': ('style.css', 'text/css'),
                '/workspace.css': ('workspace.css', 'text/css'),
                '/design.css': ('design.css', 'text/css'),
                '/v2.css': ('v2.css', 'text/css'),
                '/client.js': ('client.js', 'text/javascript'),
                '/identity.js': ('identity.js', 'text/javascript'),
                '/ocr/tesseract.min.js': ('ocr/tesseract.min.js', 'text/javascript'),
                '/ocr/worker.min.js': ('ocr/worker.min.js', 'text/javascript'),
                '/ocr/tesseract-core-lstm.wasm.js': ('ocr/tesseract-core-lstm.wasm.js', 'text/javascript'),
                '/ocr/eng.traineddata.gz': ('ocr/eng.traineddata.gz', 'application/octet-stream'),
                '/avatars/stage.html': ('avatars/stage.html', 'text/html'),
                '/avatars/stage.js': ('avatars/stage.js', 'text/javascript'),
                '/avatars/stage.css': ('avatars/stage.css', 'text/css'),
                '/assistant.js': ('assistant.js', 'text/javascript'),
                '/team.js': ('team.js', 'text/javascript'),
                '/calendar.js': ('calendar.js', 'text/javascript'),
                '/chat.js': ('chat.js', 'text/javascript'),
                '/speech.js': ('speech.js', 'text/javascript'),
                '/family.svg': ('family.svg','image/svg+xml'),
                '/arrow.svg': ('arrow.svg','image/svg+xml'),
                '/care.js': ('care.js','text/javascript'),
                '/care.css': ('care.css','text/css'),
                '/workspace.js': ('workspace.js', 'text/javascript'),
                '/profile.js': ('profile.js', 'text/javascript'),
                '/v2_ui.js': ('v2_ui.js', 'text/javascript'),
                '/home-care.jpg': ('home-care.jpg', 'image/jpeg'),
            }
            if method == 'GET' and path in assets:
                file, mime = assets[path]
                content_type = mime if mime.startswith(('image/', 'application/octet-stream')) else f'{mime}; charset=utf-8'
                self.send_payload(200, (BASE / 'web' / file).read_bytes(), content_type)
                return
            if not path.startswith('/api/'):
                raise ApiError(404, '页面不存在。')
            if method == 'POST':
                origin = self.headers.get('Origin')
                if origin and origin != f"http://{self.headers.get('Host')}":
                    raise ApiError(403, '请求来源无效。')
                image_message = re.fullmatch(
                    r'/api/(?:orders/[0-9]{1,18}/chat/(?:community|(?:visit|dispatch)-[0-9]{1,18})'
                    r'|support/[0-9]{1,18}/chat/general)', path,
                )
                limit = (CHAT_IMAGE_MAX + 2) // 3 * 4 + 8192 if image_message or path == '/api/profile' else 16384
                if path.endswith('/card'):
                    limit = (CHAT_IMAGE_MAX+2)//3*4+8192
                if path == '/api/profile/elders':
                    limit = ((MAX_CONSENT_VIDEO + 2)//3)*4 + 32768
                payload = self.json_input(limit)
            else:
                payload = {}

            if (path in ('/api/public/verify','/api/workspace','/api/schedule','/api/inbox','/api/support/orders')
                    or path.startswith(('/api/orders','/api/feedback','/api/care/','/api/plans'))):
                self.expired_visits = expire_overdue_visits(self.server.db_path)
            query = parse_qs(url.query)
            register = method == 'POST' and path == '/api/register'
            recover = method == 'POST' and path == '/api/password/reset'
            if recover:
                self.server.limit_password_resets()
            writes = method == 'POST' and path not in ('/api/login', '/api/logout')

            with database(self.server.db_path, write=writes) as db:
                if method == 'GET' and path == '/api/public/overview':
                    self.send_json(public_overview(db))
                    return
                if method == 'GET' and path == '/api/public/verify':
                    self.server.limit_visit_verification()
                    self.send_json(public_verify_visit(db, query_value(query, 'code')))
                    return

                user = self.current_user(db)
                if method == 'POST' and path == '/api/login':
                    username = validated_string(payload, 'username', 48, True)
                    password = read_password(payload, 'password')
                    target = db.execute('SELECT * FROM users WHERE username=?', (username,)).fetchone()
                    if not target:
                        alias = FAMILY_LOGIN_ALIASES.get(username)
                        if alias:
                            target = db.execute("SELECT * FROM users WHERE username=? AND role='family'", (alias,)).fetchone()
                    salt = target['salt'] if target else '11' * 16
                    digest = password_digest(password, salt)
                    if not target or not secrets.compare_digest(digest, target['password_hash']):
                        raise ApiError(401, '账号或密码错误。')
                    if payload.get('client') == 'android' and target['role'] == 'admin':
                        raise ApiError(403, '手机端仅支持老人、家属和服务人员登录。')
                    token = secrets.token_urlsafe(32)
                    now = time.monotonic()
                    with self.server.session_lock:
                        sessions = self.server.sessions
                        for expired in [k for k, v in sessions.items() if v[1] < now]:
                            sessions.pop(expired)
                        sessions.pop(self.token(), None)
                        sessions[token] = (target['id'], now + TOKEN_LIFETIME, target['salt'])
                    public = enrich_user(db, target)
                    self.send_json(
                        public,
                        cookie=f'elder_session={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={TOKEN_LIFETIME}',
                    )
                    return
                if method == 'POST' and path == '/api/logout':
                    with self.server.session_lock:
                        self.server.sessions.pop(self.token(), None)
                    self.send_json({}, cookie='elder_session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0')
                    return
                if method == 'GET' and path == '/api/session':
                    self.send_json(enrich_user(db, user))
                    return
                if register:
                    result, status = register_account(db, payload), 201
                elif recover:
                    result, status = reset_password(db, payload), 200
                elif user is None:
                    raise ApiError(401, '请先登录。')
                else:
                    result, status = self.business(method, path, db, user, payload, query)
                    if method == 'POST' and user['role'] == 'admin':
                        team.record_admin_request(db, user, path, payload, result)

            if method == 'POST' and path == '/api/profile/password':
                with self.server.session_lock:
                    self.server.sessions.pop(self.token(), None)
                self.send_json(result, status, cookie='elder_session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0')
            elif isinstance(result, bytes):
                self.send_payload(status, result, 'image/jpeg')
            else:
                self.send_json(result, status)
        except (ApiError, ChatError, FeatureError) as e:
            self.send_json({'error': e.message}, e.status)
        except sqlite3.OperationalError:
            self.log_error('SQLite operation failed')
            self.send_json({'error': '数据服务暂不可用，请稍后重试。'}, 503)

    def business(self, method, path, db, user, payload, query):
        if path == '/api/assistant' and method == 'POST':
            return assistant_answer(db, user, payload), 200
        if path == '/api/team/chat':
            if user['role'] not in ('admin', 'worker'):
                raise ApiError(403, '工作群仅供管理员和服务人员使用。')
            if method == 'GET':
                limit = query_id(query, 'limit') or 30
                if limit > 300:
                    raise ApiError(400, '最多查看最近 300 条消息。')
                return team.team_group(db, user, limit), 200
            body = validated_string(payload, 'body', 1000, True)
            mid = db.execute('INSERT INTO team_messages(sender_id,body) VALUES(?,?)',
                             (user['id'], body)).lastrowid
            return {'id': mid}, 201
        if path == '/api/team/read' and method == 'POST':
            if user['role'] != 'worker':
                raise ApiError(403, '仅服务人员可标记待接工单为已读。')
            team.mark_dispatch_read(db, user['id'], integer(payload, 'through'))
            return {}, 200
        if path == '/api/team/manual-queue' and method == 'GET':
            if user['role'] != 'admin':
                raise ApiError(403, '仅管理员可查看人工派单队列。')
            return {'orders': team.manual_dispatch_queue(db)}, 200
        if path == '/api/team/share' and method == 'POST':
            if user['role'] != 'admin':
                raise ApiError(403, '仅管理员可发布待接服务单。')
            oid = integer(payload, 'order_id')
            body = validated_string(payload, 'body', 1000) or '这单谁有空？有意接单请点击「我来接单」。'
            post_id = team.publish_dispatch(db, user, oid, body)
            log_event(db, oid, user['id'], 'offer', 'approved', 'approved')
            return {'id': post_id}, 201
        if path == '/api/team/claim' and method == 'POST':
            if user['role'] != 'worker':
                raise ApiError(403, '仅服务人员可自愿接单。')
            oid = integer(payload, 'order_id')
            dispatch = team.open_dispatch(db, oid)
            if not dispatch or dispatch['id'] != integer(payload, 'dispatch_id'):
                raise ApiError(409, '这次接单邀请已关闭，请刷新工作群。')
            return transition(db, user, oid, 'assign', {}, from_team=True), 200
        if path in ('/api/admin/attendance', '/api/admin/activity', '/api/admin/intake-activity'):
            if user['role'] != 'admin':
                raise ApiError(403, '仅管理员可查看此页面。')
            if path == '/api/admin/activity' and method == 'GET':
                return team.admin_activity(db, page_number(query), actor_id=user['id']), 200
            if path == '/api/admin/intake-activity' and method == 'GET':
                return team.admin_activity(db, page_number(query), kinds=('家属认证核验', '代办授权核验', '登记服务对象')), 200
            if path == '/api/admin/attendance':
                if method == 'GET':
                    return team.attendance(db, query_date(query, 'day') or today_local()), 200
                day = query_date({'day': [validated_string(payload, 'day', 10, True)]}, 'day')
                return team.save_attendance(db, day, integer(payload, 'worker_id'), payload.get('status'), user), 200
        if path.startswith('/api/care/'):
            return ops.operations(db,user,method,path[10:],payload,query),200
        if path == '/api/profile/elder-private' and method == 'GET':
            elder_id = enrich_user(db, user).get('elder_id')
            if not elder_id:
                raise ApiError(403, '仅老人本人可查看这项资料。')
            return elder_private_profile(db, elder_id), 200
        if path == '/api/profile':
            if method == 'GET':
                return profile_details(db, user), 200
            return update_profile(db, user, payload), 200
        if method == 'POST' and path == '/api/profile/password':
            change_password(db, user, payload)
            return {}, 200
        if method == 'POST' and path == '/api/profile/recovery':
            verify_current_password(db, user, payload)
            return {'recovery_code': issue_recovery_code(db, user['id'])}, 200

        # Elder self-service consents & visit safety brief
        if path == '/api/elder/consents' and method in ('GET','POST'):
            if user['role'] != 'elder':
                raise ApiError(403, '授权管理仅供老人本人账号使用。')
            if method == 'POST':
                return add_elder_delegate(db, user['id'], payload), 201
            return list_elder_consents(db, user['id']), 200
        consent_match = re.fullmatch(r'/api/elder/consents/([0-9]{1,18})', path)
        if consent_match and method == 'POST':
            if user['role'] != 'elder':
                raise ApiError(403, '仅老人本人可管理代办授权。')
            return update_elder_consent(db, user['id'], int(consent_match[1]), payload), 200
        if path == '/api/elder/visit-brief' and method == 'POST':
            if user['role'] != 'elder':
                raise ApiError(403, '仅老人本人可更新个人入户安全卡。')
            elder = db.execute('SELECT id FROM elders WHERE user_id=?', (user['id'],)).fetchone()
            if not elder:
                raise ApiError(404, '未找到老人档案。')
            return save_visit_brief(db, elder['id'], payload), 200

        # Family linking to existing registered elder
        if path == '/api/profile/elders/link' and method == 'POST':
            if user['role'] != 'family':
                raise ApiError(403, '仅家属账号可申请关联已有老人账号。')
            return link_family_to_existing_elder(db, user['id'], payload), 201

        # Family managing elders
        elder_path = re.fullmatch(r'/api/profile/elders(?:/([0-9]{1,18})(/remove)?)?', path)
        if elder_path:
            if user['role'] != 'family':
                raise ApiError(403, '服务对象列表仅供家属账号管理。')
            elder_id = int(elder_path[1]) if elder_path[1] is not None else None
            if elder_path[2]:
                if method != 'POST':
                    raise ApiError(405, '该操作需要提交确认。')
                removed = db.execute(
                    'DELETE FROM elder_access WHERE user_id=? AND elder_id=?',
                    (user['id'], elder_id),
                )
                if not removed.rowcount:
                    raise ApiError(404, '未找到可删除的服务对象。')
                return {}, 200
            if method == 'POST':
                return save_elder(db, user, payload, elder_id), 201 if elder_id is None else 200
            if elder_id is not None:
                row = db.execute("""
                    SELECT a.consent_status, a.can_book, a.can_view_health,
                           d.identity_number, d.former_employer, d.marital_status,
                           d.children_location, d.health_status, d.notes
                    FROM elder_access a LEFT JOIN elder_profile_details d ON d.elder_id=a.elder_id
                    WHERE a.user_id=? AND a.elder_id=?
                """, (user['id'], elder_id)).fetchone()
                if row is None:
                    raise ApiError(404, '未找到可查看的服务对象。')
                details = dict(row)
                if details['consent_status'] in ('pending_elder', 'revoked') or not details['can_view_health']:
                    details['health_status'] = '（老人未开放健康详情查看权限）'
                    details['identity_number'] = '（受隐私保护隐藏）'
                    for field in ('former_employer','marital_status','children_location','notes'):
                        details[field] = ''
                if details['can_view_health'] and details['consent_status'] in ('active','pending_verify'):
                    db.execute('INSERT INTO brief_reads(elder_id,actor) VALUES(?,?)',(elder_id,user['id']))
                details['visit_brief'] = get_visit_brief(db, elder_id) if details['consent_status'] in ('active', 'pending_verify') and details['can_view_health'] else None
                return details, 200
            rows = db.execute("""
                SELECT e.id, e.name, e.address, e.zone, (e.user_id IS NOT NULL) AS has_account,
                       a.relationship, a.consent_status, a.can_book, a.can_view_health,
                       p.full_name, p.gender, p.age, p.phone, ce.kind AS evidence_kind, ce.created_at AS evidence_created_at
                FROM elder_access a JOIN elders e ON e.id=a.elder_id
                LEFT JOIN elder_profiles p ON p.elder_id=e.id
                LEFT JOIN elder_consent_evidence ce ON ce.family_user_id=a.user_id AND ce.elder_id=a.elder_id
                WHERE a.user_id=? ORDER BY e.id
            """, (user['id'],)).fetchall()
            items = []
            for r in rows:
                item = dict(r)
                if item['consent_status'] in ('pending_elder','revoked'):
                    for field in ('address','phone','full_name','gender','zone'):
                        item[field] = ''
                    item['age'] = None
                item['consent_label'] = CONSENT_LABELS.get(r['consent_status'], r['consent_status'])
                if item['consent_status']=='pending_verify' and item['can_book']:
                    item['consent_label']='待社区管理员核验（历史授权）'
                items.append(item)
            return items, 200

        # Admin elders & consent verification
        if path == '/api/admin/elders' and method == 'GET':
            if user['role'] != 'admin':
                raise ApiError(403, '仅社区管理员可查看全部老人档案。')
            rows = db.execute("""
                SELECT e.id, e.name, e.address, e.zone, (e.user_id IS NOT NULL) AS has_account,
                       p.full_name, p.gender, p.age, p.phone
                FROM elders e LEFT JOIN elder_profiles p ON p.elder_id=e.id
                ORDER BY e.id
            """).fetchall()
            pending = [dict(r) for r in db.execute("""
                SELECT a.user_id AS family_user_id, u.name AS family_name, a.elder_id,
                       e.name AS elder_name, a.relationship, a.consent_status,
                       ce.kind AS evidence_kind,ce.created_at AS evidence_created_at,
                       COALESCE(fi.identity_status,'incomplete') AS family_identity_status
                FROM elder_access a JOIN users u ON u.id=a.user_id JOIN elders e ON e.id=a.elder_id
                LEFT JOIN elder_consent_evidence ce ON ce.family_user_id=a.user_id AND ce.elder_id=a.elder_id
                LEFT JOIN family_identity fi ON fi.user_id=a.user_id
                WHERE a.consent_status='pending_verify' ORDER BY a.elder_id DESC
            """)]
            return {'elders': [dict(r) for r in rows], 'pending_verifications': pending}, 200
        if path == '/api/admin/consents/evidence' and method == 'GET':
            if user['role'] != 'admin':
                raise ApiError(403,'授权凭证仅供社区管理员核验。')
            uid,eid = query_id(query,'family_user_id'),query_id(query,'elder_id')
            if not uid or not eid:
                raise ApiError(400,'请选择授权申请。')
            return get_consent_evidence(db,uid,eid),200
        if path == '/api/admin/identity' and method == 'GET':
            if user['role'] != 'admin':
                raise ApiError(403,'仅社区管理员可查看待认证的家属资料。')
            return list_family_identities(db),200
        if path == '/api/admin/identity/verify' and method == 'POST':
            if user['role'] != 'admin':
                raise ApiError(403,'仅社区管理员可审核认证。')
            return review_family_identity(db,user['id'],payload),200
        if path == '/api/admin/consents/verify' and method == 'POST':
            if user['role'] != 'admin':
                raise ApiError(403, '仅社区管理员可核验代办关系。')
            return admin_verify_consent(db, payload, user['id']), 200

        if method == 'GET' and path == '/api/catalog':
            services = [{**dict(row), 'custom': row['name'] == CUSTOM_SERVICE}
                        for row in db.execute('SELECT * FROM services ORDER BY id')]
            elders = []
            if user['role'] == 'elder':
                elders = [dict(row) for row in db.execute(
                    'SELECT id, name, address, zone FROM elders WHERE user_id=?', (user['id'],)
                )]
            elif user['role'] == 'family':
                elders = [dict(row) for row in db.execute("""
                    SELECT e.id, e.name, e.zone, a.relationship, a.consent_status, a.can_book,
                           p.full_name
                    FROM elder_access a JOIN elders e ON e.id=a.elder_id
                    LEFT JOIN elder_profiles p ON p.elder_id=e.id
                    WHERE a.user_id=? AND a.consent_status IN ('active','pending_verify') AND a.can_book=1
                    ORDER BY e.id
                """, (user['id'],))]
            elif user['role'] == 'admin':
                elders = [dict(row) for row in db.execute("""
                    SELECT e.id, e.name, e.zone, p.full_name, e.address
                    FROM elders e LEFT JOIN elder_profiles p ON p.elder_id=e.id ORDER BY e.id
                """)]
            if user['role'] in ('admin', 'elder', 'family'):
                workers = [dict(row) for row in db.execute("""
                    SELECT u.id, u.name, wp.gender, wp.skills, wp.zone, wp.cert_valid_until
                    FROM users u LEFT JOIN worker_profiles wp ON wp.user_id=u.id
                    WHERE u.role='worker' ORDER BY u.name
                """)]
            else:
                allowed, args = scope(user)
                workers = [dict(row) for row in db.execute(f'''
                    SELECT DISTINCT w.id, w.name FROM orders o JOIN users w ON w.id=o.worker_id
                    WHERE {allowed} ORDER BY w.name''', args)]
            return {
                'services': services, 'elders': elders, 'workers': workers,
                'status': STATUS, 'followup_status': FOLLOWUP_STATUS,
                'outcomes': OUTCOMES, 'channels': CHANNELS, 'priorities': PRIORITIES,
                'consent_labels': CONSENT_LABELS, 'complaint_categories': list(COMPLAINT_CATEGORIES),
                'complaint_status': COMPLAINT_STATUS,
            }, 200

        if method == 'GET' and path == '/api/workspace':
            return workspace_summary(db, user), 200
        if method == 'GET' and path == '/api/schedule':
            return day_schedule(db, user, query), 200
        if method == 'GET' and path == '/api/orders/check-duplicate':
            if user['role'] not in ('elder', 'family', 'admin'):
                raise ApiError(403, '无权查重。')
            eid = query_id(query, 'elder_id')
            slot = query_value(query, 'slot')
            if not eid or len(slot) < 10:
                raise ApiError(400, '缺少老人或日期参数。')
            return {'matches': check_duplicate_orders(db, eid, slot)}, 200

        if path == '/api/complaints/eligible-orders' and method == 'GET':
            if user['role'] not in RESIDENT_ROLES:
                raise ApiError(403, '当前角色不可选择投诉关联服务单。')
            allowed, bindings = scope(user)
            return {'orders': ops.rows(db, f'''SELECT o.id,o.slot,
                COALESCE(NULLIF(o.custom_service_name,''),s.name) AS service_name
                FROM orders o JOIN services s ON s.id=o.service_id
                WHERE ({allowed}) AND o.status='closed' ORDER BY o.slot DESC,o.id DESC''', bindings)}, 200

        if path == '/api/service-quality' and method == 'GET':
            if user['role'] != 'admin':
                raise ApiError(403, '仅社区管理员可查看服务质量统计。')
            month = query_value(query, 'month')
            if not re.fullmatch(r'[1-9][0-9]{3}-(0[1-9]|1[0-2])', month):
                raise ApiError(400, '请选择有效的统计月份。')
            groups = {'ratings': ('service_feedback', 'rating'), 'complaints': ('complaints', 'status'),
                      'suggestions': ('service_suggestions', 'category')}
            result = {}
            for group, (table, column) in groups.items():
                result[group] = dict(db.execute(f'''SELECT {column},count(*) FROM {table}
                    WHERE substr(datetime(created_at,'+8 hours'),1,7)=? GROUP BY {column}''', (month,)))
            return result, 200

        if path == '/api/suggestions' and method == 'POST':
            if user['role'] not in RESIDENT_ROLES:
                raise ApiError(403, '仅老人本人或家属可提交服务建议。')
            category = validated_string(payload, 'category', 20, True)
            if category not in ('产品建议', '服务建议', '其他建议'):
                raise ApiError(400, '请选择有效的建议类型。')
            content = validated_string(payload, 'content', 800, True)
            sid = db.execute('INSERT INTO service_suggestions(user_id,category,content) VALUES(?,?,?)',
                             (user['id'], category, content)).lastrowid
            return {'id': sid}, 201

        if path == '/api/suggestions' and method == 'GET':
            if user['role'] != 'admin':
                raise ApiError(403, '仅社区管理员可查看服务建议。')
            page = page_number(query)
            total = db.execute('SELECT count(*) FROM service_suggestions').fetchone()[0]
            items = ops.rows(db, '''SELECT s.id,s.category,s.content,s.created_at,u.name AS author
                FROM service_suggestions s JOIN users u ON u.id=s.user_id
                ORDER BY s.id DESC LIMIT ? OFFSET ?''', (PAGE_SIZE, (page - 1) * PAGE_SIZE))
            return {'suggestions': items, **page_meta(total, page)}, 200

        # Confidential complaints (P0 #5)
        if path == '/api/complaints' and method == 'GET':
            return list_complaints(db, user, query_value(query, 'status'), page_number(query)), 200
        if path == '/api/complaints' and method == 'POST':
            if payload.get('order_id'):
                order_details(db,user,integer(payload,'order_id'))
            return create_complaint(db, user, payload), 201
        complaint_match = re.fullmatch(r'/api/complaints/([0-9]{1,18})', path)
        if complaint_match and method == 'POST':
            return update_complaint(db, user, int(complaint_match[1]), payload), 200

        # Recurring plans (P1 #8)
        if path == '/api/plans' and method == 'GET':
            return list_recurring_plans(db, user), 200
        if path == '/api/plans' and method == 'POST':
            return create_recurring_plan(db, user, payload), 201
        plan_match = re.fullmatch(r'/api/plans/([0-9]{1,18})(/generate)?', path)
        if plan_match and method == 'POST':
            pid = int(plan_match[1])
            if plan_match[2]:
                return generate_recurring_orders(db, user, pid), 200
            return update_recurring_plan(db, user, pid, payload), 200

        # Messaging & Support
        if method == 'GET' and path in ('/api/inbox', '/api/support/orders'):
            where, args = order_filters(query, user)
            unread = query_value(query, 'unread')
            if unread not in ('', '1'):
                raise ApiError(400, '消息筛选无效。')
            oid = query_id(query, 'order_id')
            if oid:
                where += ' AND o.id=?'
                args.append(oid)
            return inbox(db, user, where, args, unread == '1', page_number(query), PAGE_SIZE,
                         support=path == '/api/support/orders'), 200
        if method == 'GET' and path == '/api/support/accounts':
            include_all = query_value(query, 'include_all')
            if include_all not in ('', '0', '1'):
                raise ApiError(400, '联系人范围无效。')
            return support_accounts(db, user, include_all=include_all == '1'), 200
        support_path = re.fullmatch(r'/api/support/([0-9]{1,18})/chat((?:/general(?:/read|/image/[0-9]{1,18})?)?)', path)
        if support_path:
            account_id, suffix = support_path.groups()
            return support_request(
                db, user, int(account_id), method,
                suffix.strip('/').split('/') if suffix else [], query, payload,
            )

        # Orders
        if path == '/api/orders' and method == 'POST':
            return create_order(db, user, payload), 201
        if path == '/api/orders' and method == 'GET':
            return list_orders(db, user, query), 200

        # Feedback + phone follow-up recording
        if path == '/api/feedback/phone' and method == 'POST':
            return admin_record_phone_feedback(db, user, payload), 201
        if path == '/api/feedback' or path.startswith('/api/feedback/'):
            if user['role'] != 'admin':
                raise ApiError(403, '只有社区管理员可以查看和跟进服务反馈。')
            if method == 'GET' and path == '/api/feedback':
                return list_feedback(db, query), 200
            feedback_path = path.split('/')
            if (method == 'POST' and len(feedback_path) == 4 and
                    feedback_path[-1].isascii() and feedback_path[-1].isdecimal() and len(feedback_path[-1]) <= 18):
                return update_followup(db, int(feedback_path[-1]), payload), 200

        pieces = path.strip('/').split('/')
        if 3 <= len(pieces) <= 7 and pieces[:2] == ['api', 'orders'] and pieces[2].isascii() and pieces[2].isdigit() and len(pieces[2]) <= 18:
            oid = int(pieces[2])
            if pieces[3:4] == ['chat']:
                allowed, bindings = scope(user)
                order = db.execute(f'''
                    SELECT o.id, o.status, o.worker_id, w.name AS worker_name, e.name AS elder_name
                    FROM orders o JOIN elders e ON e.id=o.elder_id
                    LEFT JOIN users w ON w.id=o.worker_id
                    WHERE o.id=? AND {allowed}''', (oid, *bindings)).fetchone()
                if order is None:
                    raise ApiError(404, '未找到可查看的服务单。')
                return chat_request(db, user, order, method, pieces[4:], query, payload)
            if len(pieces) == 3 and method == 'GET':
                details = order_details(db,user,oid)
                if query.get('receipt'):
                    cid=query_id(query,'receipt')
                    ops.require(any(c['id']==cid and c['photo'] for c in details['cards']))
                    return {'image':db.execute('SELECT receipt FROM expense_cards WHERE id=?',(cid,)).fetchone()[0]},200
                if query.get('summary'):
                    return {k:details[k] for k in ('id','cards','status')},200
                if details['visit_brief']:
                    db.execute('INSERT INTO brief_reads(elder_id,actor,order_id) VALUES(?,?,?)',(details['elder_id'],user['id'],oid))
                return details,200
            if len(pieces) == 4 and method == 'POST':
                if pieces[3] == 'review':
                    return submit_feedback(db, user, oid, payload), 201
                if pieces[3] == 'reschedule':
                    return reschedule_order(db, user, oid, payload), 200
                if pieces[3] == 'reopen':
                    return reopen_order(db, user, oid, payload), 201
                return transition(db, user, oid, pieces[3], payload), 200
        raise ApiError(404, '接口不存在。')


def main():
    parser = argparse.ArgumentParser(description='居家养老管理系统 v2（四端拆分 + 套餐B）')
    parser.add_argument('--port', type=int, default=8780)
    parser.add_argument('--host', default='127.0.0.1', help='监听地址，默认仅本机可访问')
    parser.add_argument('--db', type=Path, default=None)
    args = parser.parse_args()
    use_default = args.db is None
    args.db = args.db or default_database(BASE)
    initialize(args.db)
    if use_default:
        with database(args.db, write=True) as db:
            added = seed_local_demo_examples(db, BASE)
        if added:
            print(f"已保留原有数据并新增 {added} 条新版演示工单。", flush=True)
    with ServiceServer((args.host, args.port), args.db) as server:
        print(f'居家养老管理系统 v2 已启动 http://127.0.0.1:{server.server_port}', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
