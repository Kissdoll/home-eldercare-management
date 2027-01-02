"""Add repeatable 4-role visit and support conversations to the v2 database."""
import argparse
import base64
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.migration import default_database
from backend.app import BASE, database, initialize
from backend.order_chat import send_message

BATCH = 'visit-chat-media-v2'
SUPPORT_BATCH = 'support-chat-media-v2'
CONVERSATIONS = (
    ('生活物资代购', 'groceries.jpg', (
        ('family', '食品请放在外侧，日用品单独装就好。'),
        ('worker', '好的，已经分袋放好，纸巾和米的数量也核对过了。'),
        ('elder', '能把送到门口时的照片发一张吗？'),
        ('worker', '这一袋是按清单送到的物品，蔬菜也放在里面了。', True),
        ('family', '看到了，东西都对。谢谢！🙏'),
        ('worker', '不客气，票据已一并交给老人核对。'),
    )),
    ('灯具维修与更换', 'lamp.jpg', (
        ('elder', '床头灯现在亮度稳定吗？家里只开了这盏灯。'),
        ('worker', '已试开关几次，亮度稳定，开关键也正常。'),
        ('family', '方便发张亮灯后的照片吗？我想看一下效果。'),
        ('worker', '这张是更换后开灯的效果。', True),
        ('elder', '这样晚上看书就方便了。😊'),
        ('worker', '收到，有其他使用问题可以再在这里留言。'),
    )),
    ('家具维修与换新', 'furniture.jpg', (
        ('family', '想确认一下，客厅椅背和柜门拉手都检查过了吗？'),
        ('worker', '两处都检查和加固过了，老人也一起核对了。'),
        ('elder', '椅子放回窗边原来的位置就好。'),
        ('worker', '已经放回去了，移动后又检查了一次椅背。'),
        ('family', '麻烦发张照片留个记录。'),
        ('worker', '这是整理好之后的现场照片。', True),
        ('family', '看到了，位置合适。谢谢你！😊'),
        ('worker', '不客气，后续有问题可以在这张服务单里联系我。👍'),
    )),
)

SUPPORT_CONVERSATIONS = (
    (1, 'lamp.jpg', (
        ('user', '您好，我想预约换个床头灯泡，应该选哪个项目？'),
        ('admin', '您可以选择「灯具维修与更换」，页面上有补贴费用标准和包含范围。'),
        ('user', '上门师傅怎么核实身份呢？'),
        ('admin', '派单后页面会显示 6 位一次性核验码，开门前可核对，也可参考这张亮灯示意。', True),
        ('user', '明白了，这样放心多了，谢谢！🙏'),
    )),
    (5, 'groceries.jpg', (
        ('user', '您好，我想帮家里老人代购日用品并按周送餐，可以设置周期计划吗？'),
        ('admin', '可以。在「周期计划」可设置固定每周几送餐，日用品可预约「生活物资代购」。'),
        ('user', '送到后怎么核对票据和物品？'),
        ('admin', '服务人员会在服务单聊天发送交接照片和票据示意，老人和家属都能同步看到。', True),
        ('user', '太方便了，我这就去安排。😊'),
    )),
)


def populate_visit_chats(path):
    initialize(path)
    with database(path, write=True) as db:
        db.execute('CREATE TABLE IF NOT EXISTS order_imports(name TEXT PRIMARY KEY)')
        if db.execute('SELECT 1 FROM order_imports WHERE name IN (?,?)', (BATCH,BATCH.replace('-v2','-v1'))).fetchone():
            return []
        imported = []
        now = datetime.now(timezone.utc)
        for index, (service, asset, messages) in enumerate(CONVERSATIONS):
            order = db.execute("""
                SELECT o.id, o.elder_id, o.requester_id, o.worker_id, e.user_id AS elder_uid
                FROM orders o JOIN services s ON s.id=o.service_id JOIN elders e ON e.id=o.elder_id
                WHERE s.name=? AND o.status='closed' AND o.worker_id IS NOT NULL
                ORDER BY o.id DESC LIMIT 1
            """, (service,)).fetchone()
            if order is None:
                raise RuntimeError(f'缺少「{service}」的已结案工单，请先执行 python -m scripts.populate_orders --new-services。')
            encoded = base64.b64encode((BASE / 'demo_media' / asset).read_bytes()).decode('ascii')
            senders = {
                'elder': order['elder_uid'] or order['requester_id'],
                'family': order['requester_id'],
                'worker': order['worker_id'],
            }
            thread = f"visit-{order['worker_id']}"
            last_time = now - timedelta(minutes=(len(CONVERSATIONS) - 1 - index) * 3)
            for sequence, (author, body, *photo) in enumerate(messages):
                payload = {'body': body, 'request_id': f"25e9000000000000{order['id']:012x}{sequence:04x}"}
                if photo:
                    payload['image'] = encoded
                message = send_message(db, {'id': senders[author]}, (order['id'], thread), payload)
                sent_time = last_time - timedelta(seconds=18 * (len(messages) - 1 - sequence))
                db.execute('UPDATE order_chat_messages SET created_at=? WHERE id=?',
                           (sent_time.strftime('%Y-%m-%dT%H:%M:%SZ'), message['id']))
            imported.append((order['id'], service, len(messages)))
        db.execute('INSERT INTO order_imports VALUES(?)', (BATCH,))
        return imported


def populate_support_chats(path):
    initialize(path)
    with database(path, write=True) as db:
        db.execute('CREATE TABLE IF NOT EXISTS order_imports(name TEXT PRIMARY KEY)')
        if db.execute('SELECT 1 FROM order_imports WHERE name IN (?,?)', (SUPPORT_BATCH,SUPPORT_BATCH.replace('-v2','-v1'))).fetchone():
            return 0
        admin = db.execute("SELECT id FROM users WHERE role='admin' ORDER BY id LIMIT 1").fetchone()
        if admin is None:
            raise RuntimeError('找不到社区管理员。')
        now = datetime.now(timezone.utc)
        count = 0
        for index, (account, asset, messages) in enumerate(SUPPORT_CONVERSATIONS):
            names = ("elder",) if account == 1 else ("family", "resident")
            resolved = next((row for name in names if (row := db.execute("SELECT id FROM users WHERE username=?",(name,)).fetchone())),None)
            if not resolved: raise RuntimeError("缺少演示账号")
            account = resolved[0]
            if not db.execute("SELECT 1 FROM users WHERE id=? AND role IN ('elder','family')", (account,)).fetchone():
                raise RuntimeError('找不到初始老人/家属账号。')
            encoded = base64.b64encode((BASE / 'demo_media' / asset).read_bytes()).decode('ascii')
            last_time = now - timedelta(minutes=(len(SUPPORT_CONVERSATIONS) - 1 - index) * 3)
            for sequence, (author, body, *photo) in enumerate(messages):
                payload = {'body': body, 'request_id': f"27eb000000000000{account:012x}{sequence:04x}"}
                if photo:
                    payload['image'] = encoded
                sender = account if author == 'user' else admin['id']
                message = send_message(db, {'id': sender}, (account,), payload)
                sent_time = last_time - timedelta(seconds=16 * (len(messages) - 1 - sequence))
                db.execute('UPDATE support_messages SET created_at=? WHERE id=?',
                           (sent_time.strftime('%Y-%m-%dT%H:%M:%SZ'), message['id']))
                count += 1
        db.execute('INSERT INTO order_imports VALUES(?)', (SUPPORT_BATCH,))
        return count


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--db', type=Path, default=None)
    parser.add_argument('--support', action='store_true', help='填入老人/家属与管理员的在线咨询')
    args = parser.parse_args()
    args.db = args.db or default_database(BASE)
    if args.support:
        count = populate_support_chats(args.db)
        print(f'新增 {count} 条客服消息。' if count else '本批客服消息已存在。')
        raise SystemExit(0)
    result = populate_visit_chats(args.db)
    if result:
        for order_id, service, count in result:
            print(f'YL-{order_id:04d} {service} · {count} 条消息')
    else:
        print('本批沟通记录已存在。')
