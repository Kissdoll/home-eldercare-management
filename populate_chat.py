"""Add a repeatable set of visit conversations to the course project."""
import argparse
import base64
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app import BASE, database, initialize
from order_chat import send_message

BATCH = 'visit-chat-media-v1'
SUPPORT_BATCH = 'support-chat-media-v1'
CONVERSATIONS = (
    ('生活物资代购','groceries.jpg',(
        ('resident','食品请放在外侧，日用品单独装就好。'),
        ('worker','好的，已经分袋放好，纸巾和米的数量也核对过了。'),
        ('resident','能把送到门口时的照片发一张吗？'),
        ('worker','这一袋是按清单送到的物品，蔬菜也放在里面了。',True),
        ('resident','看到了，东西都对。谢谢！🙏'),
        ('worker','不客气，票据已一并交给家里人。'),
    )),
    ('灯具维修与更换','lamp.jpg',(
        ('resident','床头灯现在亮度稳定吗？家里只开了这盏灯。'),
        ('worker','已试开关几次，亮度稳定，开关键也正常。'),
        ('resident','方便发张亮灯后的照片吗？我想给家里人看一下。'),
        ('worker','这张是更换后开灯的效果。',True),
        ('resident','这样晚上看书就方便了。😊'),
        ('worker','收到，有其他使用问题可以再在这里留言。'),
    )),
    ('家具维修与换新','furniture.jpg',(
        ('resident','想确认一下，客厅椅背和柜门拉手都检查过了吗？'),
        ('worker','两处都检查和加固过了，家里人也一起核对了。'),
        ('resident','椅子放回窗边原来的位置就好。'),
        ('worker','已经放回去了，移动后又检查了一次椅背。'),
        ('resident','麻烦发张照片给我留个记录。'),
        ('worker','这是整理好之后的现场照片。',True),
        ('resident','看到了，位置合适。谢谢你！😊'),
        ('worker','不客气，后续有问题可以在这张服务单里联系我。👍'),
    )),
)


SUPPORT_CONVERSATIONS = (
    (5,'groceries.jpg',(
        ('resident','您好，我想帮吴叔叔代购一些日用品，可以备注送到家门口吗？'),
        ('admin','可以。请预约「生活物资代购」，并在申请备注里列出物资和交接方式。'),
        ('resident','明白。我主要想确认包装和票据，有可以参考的图片吗？'),
        ('admin','这里是一张交接示意照片，送到后可以和服务人员核对物品及票据。',True),
        ('resident','看到了，我这就去填写清单。谢谢！😊'),
    )),
    (1,'lamp.jpg',(
        ('resident','您好，想给家里的老人预约灯具更换，应选哪个项目？'),
        ('admin','可以选择「灯具维修与更换」，填写服务对象、预约时间和灯具情况。'),
        ('resident','如果已经备了替换灯泡，需要一并说明吗？'),
        ('admin','可以在预约备注中说明。也可以参考这张照片，告诉服务人员是床头灯还是其他位置的灯具。',True),
        ('resident','明白了。我会把灯具位置和更换需求一起写上。'),
        ('admin','好的，提交后可从「我的预约记录」查看审核进度。'),
        ('resident','收到，谢谢！🙏'),
    )),
)


def populate_visit_chats(path):
    initialize(path)
    with database(path, write=True) as db:
        db.execute('CREATE TABLE IF NOT EXISTS order_imports(name TEXT PRIMARY KEY)')
        if db.execute('SELECT 1 FROM order_imports WHERE name=?', (BATCH,)).fetchone():
            return []
        imported = []
        now = datetime.now(timezone.utc)
        for index, (service, asset, messages) in enumerate(CONVERSATIONS):
            order = db.execute("""
                SELECT o.id,o.requester_id,o.worker_id FROM orders o
                JOIN services s ON s.id=o.service_id
                WHERE s.name=? AND o.requester_id=1 AND o.status='closed' AND o.worker_id IS NOT NULL
                ORDER BY o.id DESC LIMIT 1
            """, (service,)).fetchone()
            if order is None:
                raise RuntimeError(f'缺少「{service}」的已结案工单，请先执行 populate_orders.py --new-services。')
            encoded = base64.b64encode((BASE/'demo_media'/asset).read_bytes()).decode('ascii')
            senders = {'resident':order['requester_id'], 'worker':order['worker_id']}
            thread = f"visit-{order['worker_id']}"
            last_time = now-timedelta(minutes=(len(CONVERSATIONS)-1-index)*3)
            for sequence, (author, body, *photo) in enumerate(messages):
                payload = {'body':body,'request_id':f"15e9000000000000{order['id']:012x}{sequence:04x}"}
                if photo:
                    payload['image'] = encoded
                message = send_message(db,{'id':senders[author]},(order['id'],thread),payload)
                sent_time = last_time-timedelta(seconds=18*(len(messages)-1-sequence))
                db.execute('UPDATE order_chat_messages SET created_at=? WHERE id=?',
                           (sent_time.strftime('%Y-%m-%dT%H:%M:%SZ'),message['id']))
            imported.append((order['id'],service,len(messages)))
        db.execute('INSERT INTO order_imports VALUES(?)', (BATCH,))
        return imported


def populate_support_chats(path):
    initialize(path)
    with database(path, write=True) as db:
        db.execute('CREATE TABLE IF NOT EXISTS order_imports(name TEXT PRIMARY KEY)')
        if db.execute('SELECT 1 FROM order_imports WHERE name=?', (SUPPORT_BATCH,)).fetchone():
            return 0
        admin = db.execute("SELECT id FROM users WHERE role='admin' ORDER BY id LIMIT 1").fetchone()
        if admin is None:
            raise RuntimeError('找不到社区管理员。')
        now = datetime.now(timezone.utc)
        count = 0
        for index, (account, asset, messages) in enumerate(SUPPORT_CONVERSATIONS):
            if not db.execute("SELECT 1 FROM users WHERE id=? AND role='resident'", (account,)).fetchone():
                raise RuntimeError('找不到初始居民账号。')
            encoded = base64.b64encode((BASE/'demo_media'/asset).read_bytes()).decode('ascii')
            last_time = now-timedelta(minutes=(len(SUPPORT_CONVERSATIONS)-1-index)*3)
            for sequence, (author, body, *photo) in enumerate(messages):
                payload = {'body':body,'request_id':f"17eb000000000000{account:012x}{sequence:04x}"}
                if photo:
                    payload['image'] = encoded
                sender = account if author=='resident' else admin['id']
                message = send_message(db,{'id':sender},(account,),payload)
                sent_time = last_time-timedelta(seconds=16*(len(messages)-1-sequence))
                db.execute('UPDATE support_messages SET created_at=? WHERE id=?',
                           (sent_time.strftime('%Y-%m-%dT%H:%M:%SZ'),message['id']))
                count += 1
        db.execute('INSERT INTO order_imports VALUES(?)', (SUPPORT_BATCH,))
        return count


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--db',type=Path,default=BASE/'data'/'eldercare.sqlite3')
    parser.add_argument('--support',action='store_true',help='填入居民与管理员的在线咨询')
    args = parser.parse_args()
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
