"""Package B (P0 #1-#5 + P1 #6-#8) & 4-role consent domain helpers."""
from datetime import date, datetime, timedelta, timezone
import re
import secrets
import base64
import binascii
import struct

LOCAL_TIME = timezone(timedelta(hours=8))
PAGE_SIZE = 10
FAMILY_LOGIN_ALIASES = {'resident':'family','family':'resident','resident2':'family2','family2':'resident2'}


def page_meta(total, page, size=PAGE_SIZE):
    return {'total': total, 'page': page, 'page_size': size, 'pages': max(1, (total + size - 1) // size)}

STATUS_LABELS = {
    'pending': '待审核', 'approved': '待派单', 'assigned': '待接单',
    'accepted': '待履约', 'submitted': '服务中', 'closed': '已完成',
    'rejected': '已驳回', 'cancelled': '已取消',
}
CHANNELS = {
    'elder_web': '老人自助',
    'family_web': '家属代约',
    'phone': '社区电话代录',
    'window': '社区窗口代录',
    'home_visit': '入户走访代录',
    'recurring': '周期计划自动生成',
    'web': '线上预约',
}
PRIORITIES = {
    'urgent': '紧急优先',
    'high': '较急重点',
    'normal': '常规办理',
}
OUTCOMES = {
    'completed': '全部完成',
    'partial': '部分完成（留有待办）',
    'failed': '未完成服务',
}
CONSENT_LABELS = {
    'active': '已授权生效',
    'pending_elder': '待老人本人确认',
    'pending_verify': '待社区管理员核验',
    'revoked': '已撤回授权',
}
COMPLAINT_CATEGORIES = (
    '服务质量与遗漏',
    '迟到爽约或未通知换人',
    '沟通态度与隐私尊重',
    '代购物品或交接疑问',
    '其他服务异议',
)
LEGACY_DEMO_COMPLAINT_COPY = {
    '【课程演示】代买清单只列总额，希望能对照每项物品核算。': '【课程演示】代购清单缺少物品规格，希望能逐项核对。',
    '【课程演示】示例清单已拆分单价、数量与合计。': '【课程演示】示例清单已补齐规格和数量。',
    '【课程演示】纸质清单和页面上的费用项目顺序不同，不容易核对。': '【课程演示】纸质清单和页面上的物品顺序不同，不容易核对。',
    '【课程演示】希望代买票据能区分预估金额和实际支出。': '【课程演示】希望代购清单能区分申请物品与实际送达物品。',
}
COMPLAINT_STATUS = {
    'open': '待受理',
    'investigating': '处理中',
    'resolved': '已完成',
}
PUBLIC_EMERGENCY = {
    'community_name': '长青社区居家养老服务站',
    'official_hotline': '0591-8800-9090（虚构演示号码，请勿拨打）',
    'service_hours': '示例服务时间 08:00–18:00（非实际运营）',
    'service_address': '长青社区服务中心一楼便民大厅',
    'anti_fraud_tips': [
        '社区工作人员上门必佩戴工作证，并持有本次服务单的 6 位一次性来访核验码。',
        '若临时换人替班，旧核验码立即作废；开门前可在本页输入新核验码或通过当地社区已公开的真实联系电话核实。',
        '社区服务不会通过陌生链接索要银行卡密码或手机验证码。',
    ],
    'emergency_contacts': [
        {'period': '全天候生命急救', 'name': '急救中心 / 报警', 'phone': '120 / 110', 'note': '跌倒骨折、胸痛、意识模糊或突发危情请立即拨打，切勿填写普通预约单等待！'},
        {'period': '日间首接（08:00–20:00）', 'name': '长青社区应急值班台（演示）', 'phone': '0591-8800-9090（示例，不可拨打）', 'note': '独居失联核查、突发入户困难、当日紧急改约兜底'},
        {'period': '夜间值守（20:00–次日08:00）', 'name': '长青物业安保值班室（演示）', 'phone': '0591-8800-9119（示例，不可拨打）', 'note': '课程流程展示，不代表真实响应承诺'},
        {'period': '医疗咨询与转介', 'name': '长青社区卫生服务站（演示）', 'phone': '0591-8800-9120（示例，不可拨打）', 'note': '慢病用药疑问、家庭医生评估与医养转介'},
    ],
}


class FeatureError(Exception):
    def __init__(self, status, message):
        self.status = status
        self.message = message


def clean_str(payload, key, limit, required=False):
    value = payload.get(key, '')
    if not isinstance(value, str):
        raise FeatureError(400, '请检查填写内容。')
    value = value.strip()
    if len(value) > limit or (required and not value):
        raise FeatureError(400, '必填项为空，或内容超过长度限制。')
    return value


def clean_int(payload, key):
    value = payload.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise FeatureError(400, '请核对所选项目。')
    return value


def generate_visit_code(db):
    for _ in range(30):
        code = f'{secrets.randbelow(900000) + 100000:06d}'
        if not db.execute(
            "SELECT 1 FROM orders WHERE visit_code=? AND status IN ('assigned','accepted','submitted')",
            (code,),
        ).fetchone():
            return code
    return f'{secrets.randbelow(900000) + 100000:06d}'


def seed_deliverables_for_order(db, oid, service_id, custom_name=''):
    row = db.execute('SELECT scope_included, name FROM services WHERE id=?', (service_id,)).fetchone()
    if not row:
        return
    raw = row['scope_included'] or ''
    items = [part.strip() for part in re.split(r'[;；\n]', raw) if part.strip()]
    if not items:
        items = [custom_name or row['name']]
    for title in items[:6]:
        db.execute(
            "INSERT INTO order_deliverables(order_id, title, status, note) VALUES(?, ?, 'pending', '')",
            (oid, title[:100]),
        )


def public_overview(db):
    services = [dict(row) for row in db.execute("""
        SELECT id, name, description, scope_included, scope_excluded, coverage_type,
               price_hint, duration_min, required_tools
        FROM services ORDER BY id
    """)]
    return {
        **PUBLIC_EMERGENCY,
        'services': services,
    }


def public_verify_visit(db, code):
    code = (code or '').strip()
    if not re.fullmatch(r'[0-9]{6}', code):
        return {'valid': False, 'message': '请输入 6 位数字来访核验码。'}
    row = db.execute("""
        SELECT o.id, o.slot, o.status, o.custom_service_name,
               s.name AS base_service, w.name AS worker_name,
               wp.gender AS worker_gender, e.zone
        FROM orders o
        JOIN services s ON s.id=o.service_id
        JOIN elders e ON e.id=o.elder_id
        LEFT JOIN users w ON w.id=o.worker_id
        LEFT JOIN worker_profiles wp ON wp.user_id=o.worker_id
        WHERE o.visit_code=? AND o.status IN ('assigned','accepted','submitted')
          AND o.slot>strftime('%Y-%m-%dT%H:%M','now','+7 hours')
          AND NOT EXISTS (SELECT 1 FROM visits v WHERE v.order_id=o.id)
    """, (code,)).fetchone()
    if not row:
        return {
            'valid': False,
            'message': '核验码无效或已作废（可能已超时、退单、改派或结束）。请勿开门，并联系当地社区真实公开电话核实。',
        }
    return {
        'valid': True,
        'order_code': f"YL-{row['id']:04d}",
        'service_name': row['base_service'],
        'slot': row['slot'],
        'status': row['status'],
        'status_label': STATUS_LABELS.get(row['status'], row['status']),
        'worker_name': row['worker_name'] or '',
        'worker_gender': row['worker_gender'] or '',
        'zone': row['zone'] or '',
        'notice': '信息已核实（为保护住户隐私，免登录核验不展示门牌号和联系电话）。',
    }


def get_visit_brief(db, elder_id):
    row = db.execute("""
        SELECT b.elder_id, b.access_info, b.mobility_level, b.communication_pref,
               b.preferred_worker_gender, b.safety_risks, b.preferred_worker_id,
               b.handover_note, b.updated_at, w.name AS preferred_worker_name,
               e.zone
        FROM elders e
        LEFT JOIN elder_visit_brief b ON b.elder_id=e.id
        LEFT JOIN users w ON w.id=b.preferred_worker_id
        WHERE e.id=?
    """, (elder_id,)).fetchone()
    if not row:
        return None
    return {
        'elder_id': elder_id,
        **dict(db.execute('SELECT quiet_from,quiet_to,emergency,living_alone FROM care_preferences WHERE elder_id=?',(elder_id,)).fetchone() or {}),
        'access_info': row['access_info'] or '',
        'mobility_level': row['mobility_level'] or '',
        'communication_pref': row['communication_pref'] or '',
        'preferred_worker_gender': row['preferred_worker_gender'] or '',
        'safety_risks': row['safety_risks'] or '',
        'preferred_worker_id': row['preferred_worker_id'],
        'preferred_worker_name': row['preferred_worker_name'] or '',
        'handover_note': row['handover_note'] or '',
        'zone': row['zone'] or '长青片区',
        'updated_at': row['updated_at'] or '',
    }


def save_visit_brief(db, elder_id, payload):
    if 'quiet_from' in payload:
        start,end=(clean_str(payload,k,5) for k in ('quiet_from','quiet_to'))
        if (start or end) and (not all(re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',x) for x in (start,end)) or start>=end):
            raise FeatureError(400,'请填写完整的同日勿扰时间段，结束时间应晚于开始。')
        db.execute('''INSERT INTO care_preferences(elder_id,quiet_from,quiet_to,emergency,living_alone)
                      VALUES(?,?,?,?,?) ON CONFLICT(elder_id) DO UPDATE SET quiet_from=excluded.quiet_from,
                      quiet_to=excluded.quiet_to,emergency=excluded.emergency,living_alone=excluded.living_alone''',
                   (elder_id,start,end,clean_str(payload,'emergency',80),int(bool(payload.get('living_alone')))))
    access_info = clean_str(payload, 'access_info', 240)
    mobility_level = clean_str(payload, 'mobility_level', 160)
    communication_pref = clean_str(payload, 'communication_pref', 160)
    preferred_gender = payload.get('preferred_worker_gender', '')
    if preferred_gender not in ('', '男', '女'):
        raise FeatureError(400, '偏好服务人员性别无效。')
    safety_risks = clean_str(payload, 'safety_risks', 240)
    handover_note = clean_str(payload, 'handover_note', 300)
    preferred_worker_id = payload.get('preferred_worker_id')
    if preferred_worker_id in ('', None):
        preferred_worker_id = None
    else:
        if isinstance(preferred_worker_id, bool) or not isinstance(preferred_worker_id, int) or preferred_worker_id < 1:
            raise FeatureError(400, '首选服务人员无效。')
        if not db.execute("SELECT 1 FROM users WHERE id=? AND role='worker'", (preferred_worker_id,)).fetchone():
            raise FeatureError(400, '首选服务人员不存在。')
    if 'zone' in payload:
        zone = clean_str(payload, 'zone', 40)
        if zone:
            db.execute('UPDATE elders SET zone=? WHERE id=?', (zone, elder_id))
    db.execute("""
        INSERT INTO elder_visit_brief(
            elder_id, access_info, mobility_level, communication_pref,
            preferred_worker_gender, safety_risks, preferred_worker_id, handover_note, updated_at
        ) VALUES(?,?,?,?,?,?,?,?,strftime('%Y-%m-%dT%H:%M:%SZ','now'))
        ON CONFLICT(elder_id) DO UPDATE SET
            access_info=excluded.access_info,
            mobility_level=excluded.mobility_level,
            communication_pref=excluded.communication_pref,
            preferred_worker_gender=excluded.preferred_worker_gender,
            safety_risks=excluded.safety_risks,
            preferred_worker_id=excluded.preferred_worker_id,
            handover_note=excluded.handover_note,
            updated_at=strftime('%Y-%m-%dT%H:%M:%SZ','now')
    """, (elder_id, access_info, mobility_level, communication_pref,
          preferred_gender, safety_risks, preferred_worker_id, handover_note))
    return get_visit_brief(db, elder_id)


def update_handover_note(db, elder_id, note):
    note = (note or '').strip()[:300]
    if not note:
        return
    db.execute("""
        INSERT INTO elder_visit_brief(elder_id, handover_note, updated_at)
        VALUES(?, ?, strftime('%Y-%m-%dT%H:%M:%SZ','now'))
        ON CONFLICT(elder_id) DO UPDATE SET
            handover_note=excluded.handover_note,
            updated_at=strftime('%Y-%m-%dT%H:%M:%SZ','now')
    """, (elder_id, note))


def list_elder_consents(db, elder_user_id):
    elder = db.execute('SELECT id, name, address, zone FROM elders WHERE user_id=?', (elder_user_id,)).fetchone()
    if not elder:
        raise FeatureError(404, '未找到对应的老人档案。')
    rows = db.execute("""
        SELECT a.user_id, u.username, u.name, a.relationship, a.consent_status,
               a.can_book, a.can_view_health, a.updated_at, up.phone,
               a.consent_status='pending_verify' AND EXISTS(
                   SELECT 1 FROM elder_consent_evidence ce
                   WHERE ce.family_user_id=a.user_id AND ce.elder_id=a.elder_id
               ) AS requires_community_review
        FROM elder_access a
        JOIN users u ON u.id=a.user_id
        LEFT JOIN user_profiles up ON up.user_id=u.id
        WHERE a.elder_id=?
        ORDER BY CASE a.consent_status WHEN 'pending_elder' THEN 0 WHEN 'active' THEN 1 ELSE 2 END, u.id
    """, (elder['id'],)).fetchall()
    return {
        'elder': dict(elder),
        'visit_brief': get_visit_brief(db, elder['id']),
        'consents': [{**dict(r), 'requires_community_review': bool(r['requires_community_review']),
                      'consent_label': CONSENT_LABELS.get(r['consent_status'], r['consent_status'])} for r in rows],
    }


def log_elder_consent(db, elder_id, family_id, actor_id, event, status, relationship, can_book, can_view_health):
    # Record decisions separately from uploaded evidence. Neither overwrites the other.
    db.execute("""
        INSERT INTO elder_consent_events(elder_id, family_id, actor_id, event, consent_status,
                                         relationship, can_book, can_view_health)
        VALUES(?,?,?,?,?,?,?,?)
    """, (elder_id, family_id, actor_id, event, status, relationship, can_book, can_view_health))


def add_elder_delegate(db, elder_user_id, payload):
    elder = db.execute("SELECT id FROM elders WHERE user_id=?", (elder_user_id,)).fetchone()
    if not elder:
        raise FeatureError(404, '未找到老人档案。')
    username = clean_str(payload, 'family_username', 48, True)
    relationship = clean_str(payload, 'relationship', 30, True)
    can_book, can_view = payload.get('can_book'), payload.get('can_view_health')
    if type(can_book) is not bool or type(can_view) is not bool or not (can_book or can_view):
        raise FeatureError(400, '请明确选择权限，至少授权一项。')

    # Match the sign-in name exactly. Use only the project's four legacy aliases,
    # and only when the name itself does not exist (same rule as sign-in).
    account = db.execute("SELECT id,role FROM users WHERE username=?", (username,)).fetchone()
    if account is None and username in FAMILY_LOGIN_ALIASES:
        account = db.execute("SELECT id,role FROM users WHERE username=?", (FAMILY_LOGIN_ALIASES[username],)).fetchone()
    if not account or account['role'] != 'family':
        raise FeatureError(404, '未找到该家属账号，请核对对方的完整登录账号。')
    eid, fid = elder['id'], account['id']
    existing = db.execute("SELECT consent_status FROM elder_access WHERE elder_id=? AND user_id=?", (eid,fid)).fetchone()
    if existing:
        raise FeatureError(409, '此人已有授权记录，请在原卡片上查看或管理，不能重复新增。')
    db.execute("""
        INSERT INTO elder_access(user_id,elder_id,relationship,consent_status,can_book,can_view_health)
        VALUES(?,?,?,'active',?,?)
    """, (fid, eid, relationship, can_book, can_view))
    log_elder_consent(db,eid,fid,elder_user_id,'add','active',relationship,can_book,can_view)
    return list_elder_consents(db, elder_user_id)


def update_elder_consent(db, elder_user_id, family_user_id, payload):
    elder = db.execute('SELECT id FROM elders WHERE user_id=?', (elder_user_id,)).fetchone()
    if not elder:
        raise FeatureError(404, '未找到老人档案。')
    existing = db.execute(
        'SELECT relationship, consent_status, can_book, can_view_health FROM elder_access WHERE user_id=? AND elder_id=?',
        (family_user_id, elder['id']),
    ).fetchone()
    if not existing:
        raise FeatureError(404, '未找到该家属的关联记录。')
    status = payload.get('consent_status', existing['consent_status'])
    if status not in ('active', 'revoked'):
        raise FeatureError(400, '授权状态仅可设为生效或撤回。')
    book = payload.get('can_book', bool(existing['can_book']))
    view = payload.get('can_view_health', bool(existing['can_view_health']))
    if type(book) is not bool or type(view) is not bool:
        raise FeatureError(400, '请明确选择授权权限。')
    if status == 'active' and existing['consent_status'] == 'pending_verify' and db.execute(
        'SELECT 1 FROM elder_consent_evidence WHERE family_user_id=? AND elder_id=?',
        (family_user_id, elder['id']),
    ).fetchone():
        raise FeatureError(409, '已存档的授权凭证须由社区管理员核验，不能直接生效。')
    if status == 'active' and existing['consent_status'] == 'revoked' and not (book or view):
        raise FeatureError(400, '恢复授权时请重新选择至少一项权限。')
    can_book, can_view_health = int(book), int(view)
    if status == 'revoked':
        can_book = 0
        can_view_health = 0
    db.execute("""
        UPDATE elder_access
        SET consent_status=?, can_book=?, can_view_health=?, updated_at=strftime('%Y-%m-%dT%H:%M:%SZ','now')
        WHERE user_id=? AND elder_id=?
    """, (status, can_book, can_view_health, family_user_id, elder['id']))
    log_elder_consent(db,elder['id'],family_user_id,elder_user_id,'update',status,
                      existing['relationship'],can_book,can_view_health)
    return list_elder_consents(db, elder_user_id)


def link_family_to_existing_elder(db, family_user_id, payload):
    elder_username = clean_str(payload, 'elder_username', 48, True)
    relationship = clean_str(payload, 'relationship', 30, True)
    elder = db.execute("""
        SELECT e.id, e.user_id, u.name
        FROM users u JOIN elders e ON e.user_id=u.id
        WHERE u.username=? AND u.role='elder'
    """, (elder_username,)).fetchone()
    if not elder:
        raise FeatureError(404, '未找到该老人账号，请核对老人登录账号。')
    existing = db.execute(
        'SELECT consent_status FROM elder_access WHERE user_id=? AND elder_id=?',
        (family_user_id, elder['id']),
    ).fetchone()
    if existing and existing['consent_status'] in ('active', 'pending_elder'):
        raise FeatureError(409, '您已提交过与该老人的关联申请。')
    db.execute("""
        INSERT INTO elder_access(user_id, elder_id, relationship, consent_status, can_book, can_view_health, updated_at)
        VALUES(?,?,?,'pending_elder',1,1,strftime('%Y-%m-%dT%H:%M:%SZ','now'))
        ON CONFLICT(user_id, elder_id) DO UPDATE SET
            relationship=excluded.relationship,
            consent_status='pending_elder',
            can_book=1,
            can_view_health=1,
            updated_at=strftime('%Y-%m-%dT%H:%M:%SZ','now')
    """, (family_user_id, elder['id'], relationship))
    return {'id': elder['id'], 'consent_status': 'pending_elder', 'message': '关联申请已发送，请老人本人登录确认后生效。'}


MAX_CONSENT_VIDEO = 8 * 1024 * 1024
MAX_CONSENT_SIGNATURE = 500 * 1024
CONSENT_TEXT = '老人本人自愿同意申请人代办居家养老服务及查看相应档案，社区管理员核验后生效，可撤回。'

def parse_consent_evidence(payload):
    proof = payload.get('consent_evidence')
    if not isinstance(proof, dict):
        raise FeatureError(400, '请先存档老人本人手写电子签名或同意视频。')
    kind, mime, encoded = proof.get('kind'), proof.get('mime'), proof.get('data')
    allowed = {'signature': ('image/png',), 'video': ('video/mp4','video/webm')}
    if not isinstance(kind,str) or kind not in allowed or not isinstance(mime,str) or mime not in allowed[kind] or not isinstance(encoded,str):
        raise FeatureError(400, '授权凭证类型无效，请使用手写签名 PNG 或同意视频 MP4/WebM。')
    maximum = MAX_CONSENT_SIGNATURE if kind == 'signature' else MAX_CONSENT_VIDEO
    if len(encoded) > ((maximum + 2)//3)*4:
        raise FeatureError(400, '授权凭证过大，请缩短视频或重新签名。')
    try:
        content = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise FeatureError(400, '授权凭证编码无效。')
    valid = False
    if kind == 'signature' and len(content) >= 45:
        if content.startswith(b'\x89PNG\r\n\x1a\n') and content[12:16] == b'IHDR':
            w,h = struct.unpack('>II',content[16:24])
            valid = 1 <= w <= 2400 and 1 <= h <= 2400 and content.endswith(b'IEND\xaeB\x60\x82') and b'IDAT' in content
    elif mime == 'video/mp4':
        valid = len(content) >= 32 and content[4:8] == b'ftyp'
    elif mime == 'video/webm':
        valid = len(content) >= 32 and content.startswith(b'\x1a\x45\xdf\xa3')
    if not valid or len(content) > maximum:
        raise FeatureError(400, '授权凭证内容或大小无效。')
    return kind,mime,content

def save_consent_evidence(db, family_user_id, elder_id, proof):
    kind,mime,content = proof
    db.execute("""INSERT INTO elder_consent_evidence
        (family_user_id,elder_id,kind,mime,content,consent_text)
        VALUES(?,?,?,?,?,?)""", (family_user_id,elder_id,kind,mime,content,CONSENT_TEXT))

def get_consent_evidence(db, family_user_id, elder_id):
    row = db.execute("""SELECT kind,mime,content,created_at,consent_text
        FROM elder_consent_evidence WHERE family_user_id=? AND elder_id=?""",
        (family_user_id,elder_id)).fetchone()
    if row is None:
        raise FeatureError(404,'未找到授权凭证，历史记录可能早于凭证功能。')
    return {**{k:row[k] for k in ('kind','mime','created_at','consent_text')},
            'data':base64.b64encode(row['content']).decode('ascii')}

def family_identity(db, user_id):
    row = db.execute("""SELECT identity_number,residence,marital_status,identity_status
        FROM family_identity WHERE user_id=?""",(user_id,)).fetchone()
    return dict(row) if row else {'identity_number':'','residence':'','marital_status':'','identity_status':'incomplete'}

def valid_identity_number(number):
    if not re.fullmatch(r'[1-9][0-9]{16}[0-9X]', number):
        return False
    try:
        birthday = date(int(number[6:10]), int(number[10:12]), int(number[12:14]))
        if birthday > date.today() or birthday.year < 1900:
            return False
    except ValueError:
        return False
    weights = (7,9,10,5,8,4,2,1,6,3,7,9,10,5,8,4,2)
    return '10X98765432'[sum(int(x)*w for x,w in zip(number[:17],weights))%11] == number[-1]

def update_family_identity(db, user_id, existing_name, name, payload):
    old = family_identity(db,user_id)
    if not any(k in payload for k in ('identity_number','residence','marital_status')) and existing_name == name:
        return
    combined = {**old,**payload}
    number = clean_str(combined,'identity_number',18).upper()
    residence = clean_str(combined,'residence',160)
    marital = clean_str(combined,'marital_status',30)
    if number and not valid_identity_number(number):
        raise FeatureError(400,'请填写格式及校验位正确的18位身份证号。')
    if marital not in ('','未婚','已婚','离异','丧偶','其他','不便透露'):
        raise FeatureError(400,'请选择有效的婚姻状况。')
    complete = bool(number and residence and marital)
    if number and db.execute("SELECT 1 FROM family_identity WHERE identity_number=? AND user_id<>?",(number,user_id)).fetchone():
        raise FeatureError(409,'该身份证号已在另一个家属账号登记，请联系社区管理员核实。')
    changed = (number,residence,marital,name) != (old['identity_number'],old['residence'],old['marital_status'],existing_name)
    if changed or (complete and old['identity_status']=='incomplete'):
        status = 'pending' if complete else 'incomplete'
        db.execute("""INSERT INTO family_identity(user_id,identity_number,residence,marital_status,identity_status,submitted_at)
            VALUES(?,?,?,?,?,strftime('%Y-%m-%dT%H:%M:%SZ','now'))
            ON CONFLICT(user_id) DO UPDATE SET identity_number=excluded.identity_number,residence=excluded.residence,
            marital_status=excluded.marital_status,identity_status=excluded.identity_status,submitted_at=excluded.submitted_at,
            reviewed_at=NULL,reviewed_by=NULL""",(user_id,number,residence,marital,status))

def list_family_identities(db):
    return {'items':[dict(r) for r in db.execute("""SELECT u.id AS user_id,u.name,u.username,
        i.identity_number,i.residence,i.marital_status,i.identity_status,i.submitted_at
        FROM family_identity i JOIN users u ON u.id=i.user_id
        WHERE u.role='family' AND i.identity_status='pending' ORDER BY i.submitted_at DESC,u.id""")]}

def review_family_identity(db, admin_id, payload):
    uid = clean_int(payload,'user_id')
    approved = payload.get('approved')
    if type(approved) is not bool:
        raise FeatureError(400,'请选择通过或退回。')
    status = 'verified' if approved else 'incomplete'
    res = db.execute("""UPDATE family_identity SET identity_status=?,reviewed_by=?,
        reviewed_at=strftime('%Y-%m-%dT%H:%M:%SZ','now')
        WHERE user_id=? AND identity_status='pending' AND EXISTS(SELECT 1 FROM users WHERE id=? AND role='family')""",
        (status,admin_id,uid,uid))
    if not res.rowcount:
        raise FeatureError(404,'未找到待核验家属认证。')
    return {'user_id':uid,'identity_status':status}

def admin_verify_consent(db, payload, admin_id=None):
    family_user_id = clean_int(payload, 'family_user_id')
    elder_id = clean_int(payload, 'elder_id')
    proof = db.execute('SELECT kind FROM elder_consent_evidence WHERE family_user_id=? AND elder_id=?',
                       (family_user_id,elder_id)).fetchone()
    approved = payload.get('approved', True)
    if type(approved) is not bool:
        raise FeatureError(400,'请选择通过或拒绝。')
    if proof:
        if payload.get('reviewed') is not True:
            raise FeatureError(400,'请先查看老人签名或同意视频并确认核验。')
        if approved and family_identity(db,family_user_id)['identity_status'] != 'verified':
            raise FeatureError(409,'请先完成该家属的个人身份认证。')
    status = 'active' if approved else 'revoked'
    res = db.execute("""
        UPDATE elder_access SET consent_status=?,can_book=?,can_view_health=?,
          updated_at=strftime('%Y-%m-%dT%H:%M:%SZ','now')
        WHERE user_id=? AND elder_id=? AND consent_status='pending_verify'
    """, (status,int(approved),int(approved),family_user_id,elder_id))
    if not res.rowcount:
        raise FeatureError(404, '未找到待社区核验的关联记录。')
    if proof:
        db.execute("""UPDATE elder_consent_evidence SET reviewed_by=?,reviewed_at=strftime('%Y-%m-%dT%H:%M:%SZ','now')
          WHERE family_user_id=? AND elder_id=?""",(admin_id,family_user_id,elder_id))
    return {'family_user_id': family_user_id, 'elder_id': elder_id, 'consent_status': status}


def dispatch_recommendations(db, order_id):
    order = db.execute("""
        SELECT o.id, o.elder_id, o.slot, o.worker_id, o.service_id, o.duration_hours,
               s.required_skill, e.zone AS elder_zone,
               b.preferred_worker_gender, b.preferred_worker_id
        FROM orders o
        JOIN services s ON s.id=o.service_id
        JOIN elders e ON e.id=o.elder_id
        LEFT JOIN elder_visit_brief b ON b.elder_id=o.elder_id
        WHERE o.id=?
    """, (order_id,)).fetchone()
    if not order:
        return []
    from backend.care_ops import quiet_warning
    quiet = quiet_warning(db,order['elder_id'],order['slot'])
    day = order['slot'][:10]
    hour = int(order['slot'][11:13])
    req_skill = (order['required_skill'] or '').strip()
    elder_zone = order['elder_zone'] or ''
    pref_gender = order['preferred_worker_gender'] or ''
    pref_worker_id = order['preferred_worker_id']

    workers = db.execute("""
        SELECT u.id, u.name, wp.gender, wp.skills, wp.certificate_info,
               wp.cert_valid_until, wp.zone, wp.max_daily_orders, a.status AS attendance_status
        FROM users u
        LEFT JOIN worker_profiles wp ON wp.user_id=u.id
        LEFT JOIN worker_attendance a ON a.worker_id=u.id AND a.day=?
        WHERE u.role='worker'
        ORDER BY u.id
    """, (day,)).fetchall()

    results = []
    for w in workers:
        wid = w['id']
        skills_list = [s.strip() for s in (w['skills'] or '').split(',') if s.strip()]
        skill_match = not req_skill or req_skill=='通用' or req_skill in skills_list
        w_gender = w['gender'] or ''
        if not pref_gender:
            gender_match = 'neutral'
        elif w_gender == pref_gender:
            gender_match = 'match'
        else:
            gender_match = 'mismatch'
        is_preferred = (pref_worker_id == wid)
        day_orders = db.execute("""
            SELECT o.id, o.slot, o.duration_hours, e.zone
            FROM orders o JOIN elders e ON e.id=o.elder_id
            WHERE o.worker_id=? AND o.id<>? AND o.slot LIKE ?
              AND o.status IN ('assigned','accepted','submitted','closed')
        """, (wid, order_id, day + '%')).fetchall()
        same_slot_conflict = any(
            int(r['slot'][11:13]) < hour + order['duration_hours']
            and hour < int(r['slot'][11:13]) + r['duration_hours'] for r in day_orders
        )
        warnings = [quiet] if quiet else []
        if w['attendance_status'] in ('leave', 'absent'):
            warnings.append('预约日请假' if w['attendance_status'] == 'leave' else '预约日缺勤')
        if same_slot_conflict:
            warnings.append('同时段已有任务（冲突不可派）')
        for r in day_orders:
            r_hour = int(r['slot'][11:13])
            if abs(r_hour - hour) == 1:
                if (r['zone'] or '') != elder_zone:
                    warnings.append(f"相邻时段 {r['slot'][11:16]} 在{r['zone']}，跨片区路程缓冲不足")
                else:
                    warnings.append(f"与 {r['slot'][11:16]} 紧邻，需预留入户缓冲")
        max_daily = w['max_daily_orders'] or 6
        if len(day_orders) >= max_daily:
            warnings.append(f'当日已排 {len(day_orders)} 单，达到负荷上限')
        if not skill_match:
            warnings.append(f'缺少该服务所需技能「{req_skill}」')
        if gender_match == 'mismatch':
            warnings.append(f'老人偏好{pref_gender}性服务人员')
        score = 50
        if same_slot_conflict:
            score -= 100
        if skill_match:
            score += 30
        else:
            score -= 40
        if is_preferred:
            score += 20
        if gender_match == 'match':
            score += 10
        elif gender_match == 'mismatch':
            score -= 15
        if (w['zone'] or '') == elder_zone:
            score += 8
        score -= len(warnings) * 5
        results.append({
            'id': wid,
            'name': w['name'],
            'gender': w_gender,
            'zone': w['zone'] or '',
            'skills': skills_list,
            'certificate_info': w['certificate_info'] or '',
            'cert_valid_until': w['cert_valid_until'] or '',
            'required_skill': req_skill,
            'skill_match': skill_match,
            'gender_match': gender_match,
            'is_preferred': is_preferred,
            'override_required':bool(quiet or any('跨片区' in x for x in warnings) or len(day_orders)>=max_daily or gender_match=='mismatch'),
            'same_slot_conflict': same_slot_conflict,
            'attendance_status': w['attendance_status'],
            'daily_count': len(day_orders),
            'max_daily_orders': max_daily,
            'warnings': warnings,
            'score': score,
            'is_current': order['worker_id'] == wid,
        })
    results.sort(key=lambda item: (-item['score'], item['id']))
    return results


def check_duplicate_orders(db, elder_id, slot):
    day = slot[:10]
    rows = db.execute("""
        SELECT o.id, o.slot, o.status, o.source_channel,
               COALESCE(NULLIF(o.custom_service_name,''), s.name) AS service_name
        FROM orders o JOIN services s ON s.id=o.service_id
        WHERE o.elder_id=? AND o.slot LIKE ?
          AND o.status NOT IN ('rejected','cancelled')
        ORDER BY o.slot
    """, (elder_id, day + '%')).fetchall()
    return [
        {
            'id': r['id'],
            'code': f"YL-{r['id']:04d}",
            'slot': r['slot'],
            'status': r['status'],
            'status_label': STATUS_LABELS.get(r['status'], r['status']),
            'service_name': r['service_name'],
            'source_channel': CHANNELS.get(r['source_channel'], r['source_channel']),
            'exact_conflict': r['slot'] == slot,
        }
        for r in rows
    ]


def create_complaint(db, user, payload):
    if user['role'] not in ('elder', 'family'):
        raise FeatureError(403, '仅老人本人或家属可提交服务投诉。')
    category = clean_str(payload, 'category', 40, True)
    if category not in COMPLAINT_CATEGORIES:
        raise FeatureError(400, '请选择有效的投诉分类。')
    content = clean_str(payload, 'content', 800, True)
    anonymous = 1 if payload.get('anonymous') else 0
    order_id = payload.get('order_id')
    if order_id in ('', None):
        order_id = None
    else:
        order_id = clean_int(payload, 'order_id')
        order = db.execute('SELECT status FROM orders WHERE id=?', (order_id,)).fetchone()
        if not order:
            raise FeatureError(404, '关联服务单不存在。')
        if order['status'] != 'closed':
            raise FeatureError(400, '只能关联已结单的服务单。')
    deadline = (datetime.now(LOCAL_TIME) + timedelta(days=2)).strftime('%Y-%m-%d')
    cid = db.execute("""
        INSERT INTO complaints(order_id, reporter_id, reporter_role, anonymous, category, content, status, deadline_at)
        VALUES(?,?,?,?,?,?,'open',?)
    """, (order_id, user['id'], user['role'], anonymous, category, content, deadline)).lastrowid
    return {'id': cid, 'status': 'open', 'deadline_at': deadline}


def list_complaints(db, user, status_filter='', page=1):
    if user['role'] == 'worker':
        raise FeatureError(403, '为保障投诉保密性，服务人员不可访问投诉记录。')
    clauses, args = [], []
    if user['role'] in ('elder', 'family'):
        clauses.append('c.reporter_id=?')
        args.append(user['id'])
    if status_filter=='due':
        clauses.append("c.status<>'resolved' AND c.deadline_at<>'' AND c.deadline_at<=date('now','+8 hours','+1 day')")
    elif status_filter:
        if status_filter not in COMPLAINT_STATUS:
            raise FeatureError(400, '投诉状态筛选无效。')
        clauses.append('c.status=?')
        args.append(status_filter)
    where = (' WHERE ' + ' AND '.join(clauses)) if clauses else ''
    total = db.execute(f'SELECT COUNT(*) FROM complaints c{where}', args).fetchone()[0]
    rows = db.execute(f"""
        SELECT c.*, (SELECT u.name FROM admin_activity a JOIN users u ON u.id=a.actor_id
               WHERE a.kind='投诉处理' AND a.subject=CAST(c.id AS TEXT) ORDER BY a.id DESC LIMIT 1) AS processed_by,
               (SELECT answer FROM complaint_reply WHERE complaint_id=c.id) AS answer,
               cast(julianday(c.deadline_at)-julianday(date('now','+8 hours')) AS INTEGER) AS remaining,
               u.name AS reporter_name,
               COALESCE(NULLIF(o.custom_service_name,''), s.name, '') AS service_name,
               w.name AS worker_name, e.name AS elder_name
        FROM complaints c
        JOIN users u ON u.id=c.reporter_id
        LEFT JOIN orders o ON o.id=c.order_id
        LEFT JOIN services s ON s.id=o.service_id
        LEFT JOIN users w ON w.id=o.worker_id
        LEFT JOIN elders e ON e.id=o.elder_id
        {where}
        ORDER BY (c.status='resolved'), c.deadline_at='', c.deadline_at, c.id DESC
        LIMIT ? OFFSET ?
    """, (*args, PAGE_SIZE, (page - 1) * PAGE_SIZE)).fetchall()
    items = []
    for r in rows:
        item = dict(r)
        if item['category'] == '收费或代买票据疑问':
            item['category'] = '代购物品或交接疑问'
            for field in ('content', 'resolution_note'):
                item[field] = LEGACY_DEMO_COMPLAINT_COPY.get(item[field], item[field])
        if item['anonymous'] and user['role'] == 'admin':
            # Keep the complaint ID for handling, not the identity or linked household.
            item.update(reporter_name='匿名反映人', reporter_id=None, reporter_role=None,
                        order_id=None, elder_name=None, worker_name=None, service_name='')
        if user['role'] != 'admin':
            item.pop('processed_by', None)
        item['status_label'] = COMPLAINT_STATUS.get(item['status'], item['status'])
        items.append(item)
    return {'complaints': items, **page_meta(total, page)}


def update_complaint(db, user, cid, payload):
    if user['role'] != 'admin':
        raise FeatureError(403, '只有社区管理员可以处置投诉。')
    status = clean_str(payload, 'status', 20, True)
    if status not in COMPLAINT_STATUS:
        raise FeatureError(400, '无效的处置状态。')
    handler_name = clean_str(payload, 'handler_name', 40)
    deadline_at = clean_str(payload, 'deadline_at', 20)
    resolution_note = clean_str(payload, 'resolution_note', 600)
    conflict = db.execute("""SELECT u.name FROM complaints c JOIN orders o ON o.id=c.order_id
                          JOIN users u ON u.id=o.worker_id WHERE c.id=?""",(cid,)).fetchone()
    if conflict and conflict[0] in ''.join(handler_name.split()):
        raise FeatureError(409,'请安排独立承办人，涉事人员需要回避。')
    if status=='resolved':
        if not handler_name or not resolution_note:
            raise FeatureError(400,'办结前请填写承办人和处理结果。')
        db.execute("DELETE FROM complaint_reply WHERE complaint_id=? AND answer='需要再次回访'",(cid,))
    if deadline_at:
        try:
            if date.fromisoformat(deadline_at).isoformat()!=deadline_at:
                raise ValueError
        except ValueError:
            raise FeatureError(400,'请填写有效日期。')
    else:
        deadline_at=(datetime.now(LOCAL_TIME)+timedelta(days=2)).date().isoformat()
    res = db.execute("""
        UPDATE complaints
        SET status=?, handler_name=?, deadline_at=?, resolution_note=?,
            updated_at=strftime('%Y-%m-%dT%H:%M:%SZ','now')
        WHERE id=?
    """, (status, handler_name, deadline_at, resolution_note, cid))
    if not res.rowcount:
        raise FeatureError(404, '未找到该投诉记录。')
    return {'id': cid, 'status': status}


def list_recurring_plans(db, user):
    if user['role'] == 'worker':
        raise FeatureError(403, '周期服务计划由老人、家属或社区管理。')
    if user['role'] == 'elder':
        where, args = 'e.user_id=?', (user['id'],)
    elif user['role'] == 'family':
        where = """(p.creator_id=? OR EXISTS(
            SELECT 1 FROM elder_access a
            WHERE a.user_id=? AND a.elder_id=p.elder_id AND (a.consent_status='active' OR (a.consent_status='pending_verify' AND a.can_book=1))
        ))"""
        args = (user['id'], user['id'])
    else:
        where, args = '1=1', ()
    rows = db.execute(f"""
        SELECT p.*, e.name AS elder_name, s.name AS service_name, u.name AS creator_name,
               (SELECT count(*) FROM orders o WHERE o.plan_id=p.id AND o.status NOT IN ('rejected','cancelled')) AS generated_count
        FROM recurring_plans p
        JOIN elders e ON e.id=p.elder_id
        JOIN services s ON s.id=p.service_id
        JOIN users u ON u.id=p.creator_id
        WHERE {where}
        ORDER BY CASE p.status WHEN 'active' THEN 0 WHEN 'paused' THEN 1 ELSE 2 END, p.id DESC
    """, args).fetchall()
    plans = [dict(r) for r in rows]
    for p in plans:
        p['changes']=dict(db.execute('SELECT original,replacement FROM plan_changes WHERE plan_id=?',(p['id'],)))
        p['generated']=dict(db.execute("SELECT slot,id FROM orders WHERE plan_id=? AND status NOT IN ('rejected','cancelled')",(p['id'],)))
    return {'plans':plans}


def create_recurring_plan(db, user, payload):
    if user['role'] not in ('elder', 'family', 'admin'):
        raise FeatureError(403, '当前角色不能创建周期服务计划。')
    service_id = clean_int(payload, 'service_id')
    service = db.execute('SELECT name FROM services WHERE id=?', (service_id,)).fetchone()
    if not service or service['name'] == '其它':
        raise FeatureError(400, '周期计划请选择标准服务项目。')
    if user['role'] == 'elder':
        row = db.execute('SELECT id FROM elders WHERE user_id=?', (user['id'],)).fetchone()
        if not row:
            raise FeatureError(404, '未找到老人档案。')
        elder_id = row['id']
    else:
        elder_id = clean_int(payload, 'elder_id')
        if user['role'] == 'family':
            acc = db.execute("""
                SELECT 1 FROM elder_access
                WHERE user_id=? AND elder_id=? AND consent_status IN ('active','pending_verify') AND can_book=1
            """, (user['id'], elder_id)).fetchone()
            if not acc:
                raise FeatureError(403, '该服务对象尚未授权您代约周期服务。')
        elif not db.execute('SELECT 1 FROM elders WHERE id=?', (elder_id,)).fetchone():
            raise FeatureError(404, '服务对象不存在。')
    raw_days = payload.get('weekdays', '')
    if isinstance(raw_days, list):
        days = sorted({int(d) for d in raw_days if str(d).isdigit() and 1 <= int(d) <= 7})
    elif isinstance(raw_days, str):
        days = sorted({int(d.strip()) for d in raw_days.split(',') if d.strip().isdigit() and 1 <= int(d.strip()) <= 7})
    else:
        days = []
    if not days:
        raise FeatureError(400, '请至少选择一个每周服务日（周一至周日）。')
    hour = clean_str(payload, 'hour', 5, True)
    if not re.fullmatch(r'(0[89]|1[0-7]):00', hour):
        raise FeatureError(400, '请选择 08:00 至 17:00 的整点。')
    start_s = clean_str(payload, 'start_date', 10, True)
    end_s = clean_str(payload, 'end_date', 10, True)
    try:
        sd, ed = date.fromisoformat(start_s), date.fromisoformat(end_s)
    except ValueError:
        raise FeatureError(400, '请选择有效的起止日期。')
    if ed < sd or (ed - sd).days > 180:
        raise FeatureError(400, '结束日期须晚于开始日期，且计划周期不超过 180 天。')
    note = clean_str(payload, 'note', 180)
    pid = db.execute("""
        INSERT INTO recurring_plans(elder_id, creator_id, service_id, weekdays, hour, start_date, end_date, note, status)
        VALUES(?,?,?,?,?,?,?,?,'active')
    """, (elder_id, user['id'], service_id, ','.join(str(d) for d in days), hour, start_s, end_s, note)).lastrowid
    return {'id': pid}


def update_recurring_plan(db, user, pid, payload):
    if user['role'] == 'worker':
        raise FeatureError(403, '无权修改周期服务计划。')
    plan = db.execute('SELECT * FROM recurring_plans WHERE id=?', (pid,)).fetchone()
    if not plan:
        raise FeatureError(404, '未找到周期计划。')
    if user['role'] == 'elder':
        if not db.execute('SELECT 1 FROM elders WHERE id=? AND user_id=?', (plan['elder_id'], user['id'])).fetchone():
            raise FeatureError(404, '未找到周期计划。')
    elif user['role'] == 'family':
        if not db.execute(
            "SELECT 1 FROM elder_access WHERE user_id=? AND elder_id=? AND consent_status IN ('active','pending_verify') AND can_book=1",
            (user['id'], plan['elder_id']),
        ).fetchone():
            raise FeatureError(404, '未找到周期计划。')
    status = clean_str(payload, 'status', 12, True)
    if status not in ('active', 'paused', 'ended'):
        raise FeatureError(400, '无效的计划状态。')
    db.execute(
        "UPDATE recurring_plans SET status=?, updated_at=strftime('%Y-%m-%dT%H:%M:%SZ','now') WHERE id=?",
        (status, pid),
    )
    return {'id': pid, 'status': status}


def generate_recurring_orders(db, user, pid, days_ahead=14):
    if user['role'] == 'worker':
        raise FeatureError(403, '无权生成周期工单。')
    plan = db.execute('SELECT * FROM recurring_plans WHERE id=?', (pid,)).fetchone()
    if not plan:
        raise FeatureError(404, '未找到周期计划。')
    if user['role'] == 'elder':
        if not db.execute('SELECT 1 FROM elders WHERE id=? AND user_id=?', (plan['elder_id'], user['id'])).fetchone():
            raise FeatureError(404, '未找到周期计划。')
    elif user['role'] == 'family':
        if not db.execute(
            "SELECT 1 FROM elder_access WHERE user_id=? AND elder_id=? AND consent_status IN ('active','pending_verify') AND can_book=1",
            (user['id'], plan['elder_id']),
        ).fetchone():
            raise FeatureError(403, '无权操作该周期计划。')
    if plan['status'] != 'active':
        raise FeatureError(409, '仅生效中的周期计划可生成工单，请先恢复计划。')
    weekdays = {int(d) for d in plan['weekdays'].split(',') if d.isdigit()}
    now = datetime.now(LOCAL_TIME)
    start_d = max(date.fromisoformat(plan['start_date']), now.date())
    end_d = min(date.fromisoformat(plan['end_date']), (now + timedelta(days=min(days_ahead, 28))).date())
    created, skipped, conflicts = [], [], []
    changes = dict(db.execute('SELECT original,replacement FROM plan_changes WHERE plan_id=?',(pid,)))
    day = date.fromisoformat(plan['start_date']) if changes else start_d
    day = max(day,now.date()-timedelta(days=30))
    while day <= min(date.fromisoformat(plan['end_date']), now.date()+timedelta(days=30)):
        if day.isoweekday() in weekdays:
            slot = f"{day.isoformat()}T{plan['hour']}"
            slot = changes.get(slot,slot)
            if not slot or slot[:10]>end_d.isoformat():
                day += timedelta(days=1)
                continue
            scheduled = datetime.strptime(slot, '%Y-%m-%dT%H:%M').replace(tzinfo=LOCAL_TIME)
            if scheduled > now:
                already_plan = db.execute(
                    "SELECT id FROM orders WHERE plan_id=? AND slot=? AND status NOT IN ('rejected','cancelled')",
                    (pid, slot),
                ).fetchone()
                if already_plan:
                    skipped.append(slot)
                else:
                    conflict = db.execute(
                        "SELECT id FROM orders WHERE elder_id=? AND slot=? AND status NOT IN ('rejected','cancelled')",
                        (plan['elder_id'], slot),
                    ).fetchone()
                    if conflict:
                        conflicts.append({'slot': slot, 'reason': f"该时段已有其他服务单 YL-{conflict['id']:04d}，请人工协调替补时段"})
                    else:
                        oid = db.execute("""
                            INSERT INTO orders(
                                elder_id, requester_id, requester_role, service_id, slot, note,
                                status, source_channel, priority, plan_id
                            ) VALUES(?,?,?,?,?,?,'pending','recurring','normal',?)
                        """, (plan['elder_id'], user['id'], user['role'], plan['service_id'], slot, plan['note'], pid)).lastrowid
                        seed_deliverables_for_order(db, oid, plan['service_id'])
                        db.execute(
                            "INSERT INTO order_events(order_id,actor_id,action,old_status,new_status,note) VALUES(?,?,?,?,?,?)",
                            (oid, user['id'], 'create', None, 'pending', f'由周期计划 #{pid} 自动生成'),
                        )
                        created.append({'id': oid, 'code': f'YL-{oid:04d}', 'slot': slot})
        day += timedelta(days=1)
    return {'created': created, 'skipped': skipped, 'conflicts': conflicts}
