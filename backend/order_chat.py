"""Order-scoped conversations and read receipts for the four service roles."""
import base64
import binascii
import re

from backend.v2_features import PAGE_SIZE, page_meta

HISTORY_PAGE_SIZE = PAGE_SIZE
CHAT_IMAGE_MAX = 2*1024*1024
IMAGE_PREVIEW = '[图片]'
AFTER_ACCEPTANCE = {'accepted', 'submitted', 'closed'}
CLIENT_ID = re.compile(r'[0-9a-f]{32}')
RESIDENT_ROLES = {'elder', 'family'}
ROLE_TAGS = {'elder': '老人本人', 'family': '家属', 'admin': '社区管理员', 'worker': '服务人员'}


class ChatError(Exception):
    def __init__(self, status, message):
        self.status = status
        self.message = message


THREAD_RULES = (
    ('community', {'admin', 'elder', 'family'}, False),
    ('dispatch', {'admin', 'worker'}, False),
    ('visit', {'elder', 'family', 'worker'}, True),
)


def thread_label(role, kind, worker_name, elder_name=''):
    if kind == 'community':
        return '社区管理员' if role in RESIDENT_ROLES else (f'{elder_name} · 老人/家属' if elder_name else '老人与家属')
    if role == 'worker':
        return '社区管理员' if kind == 'dispatch' else (f'{elder_name} · 老人/家属' if elder_name else '老人与家属')
    return '服务人员 ' + (worker_name or '')


def channels_for(user, order):
    role = user['role']
    worker_id = order['worker_id']
    elder_name = order['elder_name'] if 'elder_name' in order.keys() else ''
    channels = []
    for kind, roles, needs_acceptance in THREAD_RULES:
        if role not in roles or (kind != 'community' and worker_id is None):
            continue
        if needs_acceptance and order['status'] not in AFTER_ACCEPTANCE:
            continue
        key = kind if kind == 'community' else f'{kind}-{worker_id}'
        channels.append((key, thread_label(role, kind, order['worker_name'], elder_name)))
    return channels


def contact_names(names):
    cleaned = (re.sub(r'（(?:新版)?体验）$', '', (name or '').strip()) for name in names)
    return '、'.join(dict.fromkeys(name for name in cleaned if name)) or '姓名未登记'


def administrator_names(db):
    return contact_names(row['name'] for row in db.execute("SELECT name FROM users WHERE role='admin' ORDER BY id"))


def worker_contact(db, order_id, kind):
    if kind == 'dispatch':
        row = db.execute("""SELECT u.name FROM order_events e JOIN users u ON u.id=e.actor_id
            WHERE e.order_id=? AND u.role='admin' AND e.action IN ('assign','reassign','offer')
            ORDER BY e.id DESC LIMIT 1""", (order_id,)).fetchone()
        return contact_names([row['name']]) if row else administrator_names(db)
    row = db.execute("""SELECT COALESCE(NULLIF(trim(p.full_name),''),owner.name) AS elder_name,
          CASE WHEN requester.role='family' THEN requester.name END AS family_name
        FROM orders o JOIN elders e ON e.id=o.elder_id
        LEFT JOIN elder_profiles p ON p.elder_id=e.id LEFT JOIN users owner ON owner.id=e.user_id
        JOIN users requester ON requester.id=o.requester_id WHERE o.id=?""", (order_id,)).fetchone()
    return contact_names(row) if row else '姓名未登记'


def unread_filter(user):
    if user['role'] == 'admin':
        return "sender.role<>'admin'", ()
    return 'm.sender_id<>?', (user['id'],)


def inbox(db, user, where, args, unread_only, page, limit, support=False):
    declarations = []
    for kind, roles, needs_acceptance in THREAD_RULES:
        if user['role'] not in roles or (kind != 'visit') != support:
            continue
        key = f"'{kind}'" if kind == 'community' else f"'{kind}-'||worker_id"
        extra = '' if kind == 'community' else ' WHERE worker_id IS NOT NULL'
        if needs_acceptance:
            states = ','.join("'" + state + "'" for state in sorted(AFTER_ACCEPTANCE))
            extra += f' AND status IN ({states})'
        declarations.append(f"SELECT visible.*, '{kind}' AS kind, {key} AS thread_key FROM visible{extra}")
    if not declarations:
        return {'threads': [], 'unread_threads': 0, **page_meta(0, page, limit)}
    unread_sql, unread_args = unread_filter(user)
    cte = f"""
        WITH visible AS (
            SELECT o.id AS order_id,o.worker_id,o.slot,o.status,o.updated_at,
                   e.name AS elder_name,COALESCE(NULLIF(o.custom_service_name,''),s.name) AS service_name,
                   w.name AS worker_name,rq.name AS requester_name
            FROM orders o JOIN elders e ON e.id=o.elder_id JOIN services s ON s.id=o.service_id
            LEFT JOIN users w ON w.id=o.worker_id
            JOIN users rq ON rq.id=o.requester_id
            WHERE {where}
        ), threads AS ({' UNION ALL '.join(declarations)}), annotated AS (
            SELECT t.*,
                (SELECT max(m.id) FROM order_chat_messages m
                 WHERE m.order_id=t.order_id AND m.thread_key=t.thread_key) AS latest,
                (SELECT count(*) FROM order_chat_messages m JOIN users sender ON sender.id=m.sender_id
                 WHERE m.order_id=t.order_id AND m.thread_key=t.thread_key
                     AND {unread_sql} AND m.id>coalesce(r.last_read_id,0)) AS unread
            FROM threads t LEFT JOIN order_chat_reads r
                 ON r.order_id=t.order_id AND r.thread_key=t.thread_key AND r.user_id=?
        )
    """
    full_args = (*args, *unread_args, user['id'])
    counts = db.execute(cte + """
        SELECT count(*) AS total,count(CASE WHEN unread>0 THEN 1 END) AS unread_threads
        FROM annotated
    """, full_args).fetchone()
    order_by = '(a.unread>0) DESC,a.latest DESC' if support else 'm.created_at DESC,a.latest DESC'
    result = db.execute(cte + f"""
        SELECT a.*,substr(m.body,1,120) AS preview,m.created_at AS last_message_at
        FROM annotated a LEFT JOIN order_chat_messages m ON m.id=a.latest
        {'WHERE a.unread>0' if unread_only else ''}
        ORDER BY {order_by},a.updated_at DESC,a.order_id DESC,a.thread_key
        LIMIT ? OFFSET ?
    """, (*full_args, limit, (page - 1) * limit))
    rows = []
    for row in result:
        item = {field: row[field] for field in (
            'order_id', 'thread_key', 'service_name', 'elder_name', 'status', 'unread', 'preview', 'last_message_at')}
        item['label'] = thread_label(user['role'], row['kind'], row['worker_name'], row['elder_name'])
        if row['kind'] == 'visit':
            item['contact_name'] = row['worker_name'] if user['role'] in RESIDENT_ROLES else f"{row['elder_name']}（老人/家属）"
        elif user['role'] == 'admin':
            item['contact_name'] = row['worker_name'] if row['kind'] == 'dispatch' else f"{row['elder_name']}（{row['requester_name']}）"
        if user['role'] == 'worker':
            item['label'] = item['contact_name'] = worker_contact(db, row['order_id'], row['kind'])
        rows.append(item)
    total = counts['unread_threads'] if unread_only else counts['total']
    return {'threads': rows, 'unread_threads': counts['unread_threads'], **page_meta(total, page, limit)}


def unread_counts(db, user, threads):
    if not threads:
        return {}
    values = ','.join('(?,?)' for _ in threads)
    bindings = [value for thread in threads for value in thread]
    unread_sql, unread_args = unread_filter(user)
    rows = db.execute(f"""
        WITH visible(order_id, thread_key) AS (VALUES {values})
        SELECT v.order_id, v.thread_key, count(*) AS unread
        FROM visible v
        JOIN order_chat_messages m ON m.order_id=v.order_id AND m.thread_key=v.thread_key
        JOIN users sender ON sender.id=m.sender_id
        LEFT JOIN order_chat_reads r ON r.order_id=v.order_id AND r.thread_key=v.thread_key
             AND r.user_id=?
        WHERE {unread_sql} AND m.id>coalesce(r.last_read_id,0)
        GROUP BY v.order_id, v.thread_key
    """, (*bindings, user['id'], *unread_args))
    return {(row['order_id'], row['thread_key']): row['unread'] for row in rows}


def list_channels(db, user, oid, channels):
    unread = unread_counts(db, user, [(oid, key) for key, _ in channels])
    return {'channels': [
        {'key': key, 'label': label, 'unread': unread.get((oid, key), 0)}
        for key, label in channels
    ]}


def cursor(query, name):
    value = query.get(name, [''])[0]
    if not value:
        return None
    if not re.fullmatch(r'[0-9]{1,18}', value):
        raise ChatError(400, '消息位置无效。')
    return int(value)


def message_storage(keys):
    if len(keys) == 1:
        return 'support_messages', 'support_reads', ('account_id',)
    return 'order_chat_messages', 'order_chat_reads', ('order_id', 'thread_key')


def image_table(message_table):
    return 'support_chat_images' if message_table == 'support_messages' else 'order_chat_images'


def message_query(table, columns):
    filters = ' AND '.join(f'm.{name}=?' for name in columns)
    return f"""
        SELECT m.id,m.body,m.created_at,sender.name AS sender_name,sender.role AS sender_role,m.sender_id,
               image.width AS image_width,image.height AS image_height
        FROM {table} m JOIN users sender ON sender.id=m.sender_id
        LEFT JOIN {image_table(table)} image ON image.message_id=m.id
        WHERE {filters}
    """


def serialize(row, user):
    role = row['sender_role']
    message = {
        'id': row['id'], 'body': row['body'], 'created_at': row['created_at'],
        'sender_name': contact_names([row['sender_name']]) if 'role' in user.keys() and user['role'] == 'worker' else row['sender_name'],
        'sender_role': role,
        'sender_role_label': ROLE_TAGS.get(role, ''),
        'mine': row['sender_id'] == user['id'],
    }
    if 'image_width' in row.keys() and row['image_width'] is not None:
        message['image'] = {'width': row['image_width'], 'height': row['image_height']}
        if message['body'] == IMAGE_PREVIEW:
            message['body'] = ''
    return message


def history(db, user, keys, query):
    before, after = cursor(query, 'before'), cursor(query, 'after')
    if before is not None and after is not None:
        raise ChatError(400, '请选择一个消息翻页方向。')
    table, _, columns = message_storage(keys)
    args = list(keys)
    statement = message_query(table, columns)
    if before is not None:
        statement += ' AND m.id<?'
        args.append(before)
    if after is not None:
        statement += ' AND m.id>?'
        args.append(after)
    statement += ' ORDER BY m.id ASC LIMIT ?' if after is not None else ' ORDER BY m.id DESC LIMIT ?'
    rows = db.execute(statement, (*args, HISTORY_PAGE_SIZE + 1)).fetchall()
    messages = rows[:HISTORY_PAGE_SIZE]
    if after is None:
        messages.reverse()
    return {'messages': [serialize(row, user) for row in messages],
            'more': len(rows) > HISTORY_PAGE_SIZE, 'page_size': HISTORY_PAGE_SIZE}


def decode_chat_image(encoded):
    error = ChatError(400, '图片格式无效或超过 2 MB，请重新选择图片。')
    if not isinstance(encoded, str) or len(encoded) > (CHAT_IMAGE_MAX + 2) // 3 * 4:
        raise error
    try:
        data = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error):
        raise error
    if len(data) > CHAT_IMAGE_MAX or not data.startswith(b'\xff\xd8') or not data.endswith(b'\xff\xd9'):
        raise error

    offset = 2
    while offset + 4 <= len(data) and data[offset] == 0xff:
        marker = data[offset + 1]
        size = int.from_bytes(data[offset + 2:offset + 4], 'big')
        if size < 2 or offset + 2 + size > len(data) or marker == 0xda:
            break
        if marker in (0xc0, 0xc1, 0xc2) and size >= 8:
            height = int.from_bytes(data[offset + 5:offset + 7], 'big')
            width = int.from_bytes(data[offset + 7:offset + 9], 'big')
            if 1 <= width <= 1600 and 1 <= height <= 1600:
                return width, height, data
            break
        offset += 2 + size
    raise error


def send_message(db, user, keys, payload):
    body = payload.get('body')
    request_id = payload.get('request_id')
    image = decode_chat_image(payload['image']) if 'image' in payload else None
    if not isinstance(body, str) or len(body.strip()) > 1000 or (not body.strip() and image is None):
        raise ChatError(400, '请输入 1 至 1000 字的消息，或添加图片。')
    if not isinstance(request_id, str) or not CLIENT_ID.fullmatch(request_id):
        raise ChatError(400, '消息标识无效，请重新输入并发送。')
    table, _, columns = message_storage(keys)
    target = ','.join(columns)
    placeholders = ','.join('?' for _ in (*keys, user['id'], request_id, body))
    result = db.execute(f"""
        INSERT INTO {table}({target},sender_id,request_id,body)
        VALUES({placeholders}) ON CONFLICT({target},sender_id,request_id) DO NOTHING
    """, (*keys, user['id'], request_id, body.strip() or IMAGE_PREVIEW))
    if image and result.rowcount:
        db.execute(f'INSERT INTO {image_table(table)}(message_id,width,height,content) VALUES(?,?,?,?)',
                   (result.lastrowid, *image))
    row = db.execute(message_query(table, columns) + ' AND m.sender_id=? AND m.request_id=?',
                     (*keys, user['id'], request_id)).fetchone()
    return serialize(row, user)


def mark_read(db, user, keys, payload):
    table, reads, columns = message_storage(keys)
    filters = ' AND '.join(f'{name}=?' for name in columns)
    last_id = payload.get('last_id')
    if (type(last_id) is not int or not 0 < last_id < 10**18 or
            not db.execute(f'SELECT 1 FROM {table} WHERE {filters} AND id=?', (*keys, last_id)).fetchone()):
        raise ChatError(400, '消息位置无效。')
    target = ','.join(columns)
    placeholders = ','.join('?' for _ in (*keys, user['id'], last_id))
    db.execute(f"""
        INSERT INTO {reads}({target},user_id,last_read_id)
        VALUES({placeholders}) ON CONFLICT({target},user_id) DO UPDATE
        SET last_read_id=max(last_read_id,excluded.last_read_id)
    """, (*keys, user['id'], last_id))
    return {'last_read_id': last_id}


def chat_request(db, user, order, method, route, query, payload):
    oid = order['id']
    channels = channels_for(user, order)
    if not route and method == 'GET':
        if user['role'] == 'worker':
            channels = [(key, worker_contact(db, oid, key.split('-', 1)[0])) for key, _ in channels]
        result = list_channels(db, user, oid, channels)
        result['order_state'] = {'status': order['status'], 'worker_id': order['worker_id']}
        return result, 200
    if not route or route[0] not in dict(channels):
        raise ChatError(404, '这个对话当前不可访问，请刷新服务单。')
    return thread_request(db, user, (oid, route[0]), method, route[1:], query, payload)


def read_image(db, keys, message_id):
    table, _, columns = message_storage(keys)
    filters = ' AND '.join(f'm.{name}=?' for name in columns)
    image = db.execute(f"""
        SELECT image.content FROM {image_table(table)} image
        JOIN {table} m ON m.id=image.message_id
        WHERE {filters} AND m.id=?
    """, (*keys, message_id)).fetchone()
    if image is None:
        raise ChatError(404, '图片不存在。')
    return image['content']


def thread_request(db, user, keys, method, route, query, payload):
    if not route and method == 'GET':
        return history(db, user, keys, query), 200
    if not route and method == 'POST':
        return send_message(db, user, keys, payload), 201
    if method == 'GET' and len(route) == 2 and route[0] == 'image' and re.fullmatch(r'[0-9]{1,18}', route[1]):
        return read_image(db, keys, int(route[1])), 200
    if route == ['read'] and method == 'POST':
        return mark_read(db, user, keys, payload), 200
    raise ChatError(404, '消息接口不存在。')


def support_accounts(db, user, *, include_all=False):
    admin = user['role'] == 'admin'
    if include_all and not admin:
        raise ChatError(403, '仅社区管理员可查看联系名册。')
    unread_sql, unread_args = unread_filter(user)
    rows = db.execute(f"""
        WITH summaries AS (
            SELECT m.account_id,max(m.id) AS latest,
                count(CASE WHEN {unread_sql} AND m.id>coalesce(r.last_read_id,0) THEN 1 END) AS unread
            FROM support_messages m JOIN users sender ON sender.id=m.sender_id
            LEFT JOIN support_reads r ON r.account_id=m.account_id AND r.user_id=?
            WHERE (? OR m.account_id=?)
            GROUP BY m.account_id
        )
        SELECT u.id,u.name,u.role,coalesce(summary.unread,0) AS unread,
               coalesce(substr(latest.body,1,120),'') AS preview,coalesce(latest.created_at,'') AS created_at
        FROM users u LEFT JOIN summaries summary ON summary.account_id=u.id
        LEFT JOIN support_messages latest ON latest.id=summary.latest
        WHERE u.role IN ('elder','family','worker') AND (? OR summary.latest IS NOT NULL)
        ORDER BY (summary.latest IS NULL), latest.created_at DESC,latest.id DESC,u.id
    """, (*unread_args, user['id'], admin, user['id'], include_all)).fetchall()
    if admin:
        return [{**dict(row), 'role_label': ROLE_TAGS.get(row['role'], '')} for row in rows]
    summary = dict(rows[0]) if rows else {'id': user['id'], 'unread': 0}
    name = administrator_names(db) if user['role'] == 'worker' else '社区管理员'
    return [{**summary, 'name': name, 'role': 'admin', 'role_label': '社区管理员'}]


def support_request(db, user, account_id, method, route, query, payload):
    if user['role'] != 'admin' and user['id'] != account_id:
        raise ChatError(404, '未找到可查看的社区管理员对话。')
    account = db.execute("SELECT name,role FROM users WHERE id=? AND role IN ('elder','family','worker')",
                         (account_id,)).fetchone()
    if account is None:
        raise ChatError(404, '未找到可查看的社区管理员对话。')
    if not route and method == 'GET':
        label = f"{account['name']}（{ROLE_TAGS.get(account['role'], '')}）" if user['role'] == 'admin' else '社区管理员'
        if user['role'] == 'worker':
            label = administrator_names(db)
        return {'channels': [{'key': 'general', 'label': label, 'unread': 0}]}, 200
    if not route or route[0] != 'general':
        raise ChatError(404, '消息接口不存在。')
    return thread_request(db, user, (account_id,), method, route[1:], query, payload)
