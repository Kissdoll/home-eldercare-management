"""Populate a v2 course database with repeatable batches of 4-role service records."""
import argparse
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from random import Random

from backend.migration import default_database
from backend.app import BASE, LOCAL_TIME, database, initialize
from backend.v2_features import seed_deliverables_for_order

BATCH = 'community-orders-200-v2'
NEW_SERVICES_BATCH = 'new-service-orders-v2'
MORE_SERVICES_BATCH = 'additional-service-orders-v2'
STATUS_COUNTS = {
    'pending': 20, 'approved': 18, 'assigned': 18, 'accepted': 20,
    'submitted': 16, 'closed': 88, 'rejected': 10, 'cancelled': 10,
}
EXTRA_ELDERS = (
    (5, '林阿姨', '长青社区荷风苑 2 栋 402', '长青片区', '外甥辈'),
    (5, '赵叔叔', '长青社区梧桐苑 5 栋 102', '长青片区', '侄辈'),
    (5, '顾奶奶', '长青社区松月苑 1 栋 303', '长青片区', '孙辈'),
    (7, '沈奶奶', '长青社区荷风苑 4 栋 305', '银杏片区', '孙辈'),
    (7, '梁叔叔', '长青社区银杏苑 3 栋 201', '银杏片区', '外甥辈'),
    (7, '周阿姨', '长青社区梧桐苑 1 栋 504', '银杏片区', '侄辈'),
)
SERVICE_DETAILS = {
    '居家助洁': (
        ('主要清洁客厅和厨房，请从北门进小区。', '完成客厅和厨房清洁，离开前已确认物品摆放。'),
        ('需要整理玄关和地面，清洁用品已经备好。', '完成玄关整理和地面清洁，已请老人确认。'),
        ('厨房台面和餐厅地面需要清洁。', '完成台面和餐厅地面清洁，并将清洁用品放回。'),
    ),
    '生活代办': (
        ('需要协助取社区服务站寄存的物品。', '已协助领取并当面交接物品。'),
        ('希望协助递交社区活动报名表。', '已递交报名表，并向老人转达活动时间。'),
        ('需要代领社区活动材料并送到家里。', '已领取活动材料，并在约定地点完成交接。'),
    ),
    '关爱探访': (
        ('希望上门聊聊近况，门铃在入户门右边。', '完成探访，记录了老人提出的日常服务需求。'),
        ('请上门前联系家属，家属会协助开门。', '已与老人及家属确认上门事项并完成探访。'),
        ('希望了解社区近期适合老年人的活动。', '完成探访，并向老人介绍了社区近期活动。'),
    ),
}
NEW_SERVICE_DETAILS = {
    '家具维修与换新': ('餐椅椅背有些松，请上门检查，顺便看一下柜门拉手。', '已紧固餐椅椅背和柜门拉手，老人确认可正常使用。'),
    '灯具维修与更换': ('床头灯不亮，家中备有同型号灯泡，请上门帮忙更换。', '已更换床头灯灯泡，现场确认照明正常。'),
    '上门事务咨询': ('想了解社区助餐登记需要哪些材料，请上门说明。', '已说明助餐登记流程，向老人留存材料清单。'),
    '家居适老化检查': ('希望查看走廊、洗手间和门槛，记录便于老人通行的改进项。', '已检查入户门槛和卫生间，向家属交接照明和防滑检查记录。'),
    '手机与设备使用协助': ('手机上的字太小，请帮忙调大字体并教老人接视频电话。', '已调大字体和来电音量，老人现场练习接听视频电话。'),
    '生活物资代购': ('请按清单代购纸巾、洗衣液和米，送到家里时核对票据。', '已按清单代购物品并送达，当面核对数量和票据无误。'),
}
MORE_SERVICE_DETAILS = {
    '上门理发': ('想修短两侧和后颈，请上门前联系家属。', '已按要求完成修剪和梳理，并清理碎发。'),
    '衣物与床品换洗': ('请帮忙更换主卧床单被套，把洗好的衣物晾在阳台。', '已更换床单被套，按要求整理并晾晒衣物。'),
    '社区助餐配送': ('社区餐点已预订一份午餐，请送到家门口。', '已领取并送达午餐一份，当面核对确认。'),
    '陪同社区活动': ('希望有人陪同参加邻里手工活动，结束后一起返回。', '已协助完成签到并陪同参加活动，活动结束后按约送回。'),
    '上门绿植养护': ('阳台有几盆绿植需要浇水和清理枯叶。', '已按指示浇水、清理枯叶并归置花盆。'),
    '快递收寄协助': ('有两个包裹在驿站，请帮忙取回并核对收件人。', '已领取两件包裹，并与老人当面核对签收。'),
}
FAILED_DETAILS = (
    '到达后未能联系服务对象，已向社区反馈并告知家属。',
    '老人临时外出，本次未能完成，已记录后续预约需求。',
    '楼栋临时停止出入，已反馈社区并说明受阻情况。',
)


def iso_utc(value):
    return value.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def order_events(status, requester, admin, worker, created, slot, note, visit_detail):
    events = []

    def record(actor, action, new, at, detail=''):
        old = events[-1][2] if events else None
        events.append((actor, action, new, old, detail, iso_utc(at)))

    record(requester, 'create', 'pending', created, note)
    if status == 'rejected':
        record(admin, 'reject', status, created + timedelta(minutes=50), '服务地点需要补充，请核对后重新提交。')
    elif status == 'cancelled':
        record(requester, 'cancel', status, created + timedelta(minutes=20), '家庭已另行安排，取消本次预约。')
    elif status != 'pending':
        record(admin, 'approve', 'approved', created + timedelta(minutes=35))
        if worker:
            record(admin, 'assign', 'assigned', created + timedelta(minutes=65))
            if status != 'assigned':
                record(worker, 'accept', 'accepted', created + timedelta(minutes=90))
            if visit_detail:
                record(worker, 'visit', 'submitted', slot + timedelta(minutes=30), visit_detail)
                if status == 'closed':
                    record(requester, 'confirm', 'closed', slot + timedelta(hours=2))
    return events


def choose_slot(rng, days, elder, worker, used_elders, used_workers):
    for day in days:
        hours = list(range(8, 18))
        rng.shuffle(hours)
        for hour in hours:
            slot = datetime.combine(day, time(hour), LOCAL_TIME)
            key = slot.strftime('%Y-%m-%dT%H:%M')
            if (elder, key) in used_elders or (worker and (worker, key) in used_workers):
                continue
            used_elders.add((elder, key))
            if worker:
                used_workers.add((worker, key))
            return slot, key
    raise RuntimeError('可用预约时段不足，未导入这一批服务记录。')


def add_related(db, oid, index, status, worker, requester, req_role, admin, events, detail, outcome):
    event_times = {event[1]: event[5] for event in events}
    if detail:
        pending_items = '部分高处整理待下次补充完成。' if outcome == 'partial' else ''
        db.execute(
            'INSERT INTO visits(order_id,worker_id,outcome,detail,pending_items,recorded_at) VALUES(?,?,?,?,?,?)',
            (oid, worker, outcome, detail, pending_items, event_times['visit']),
        )
    if status == 'closed' and outcome in ('completed', 'partial') and index % 5 != 0:
        rating = (5, 4, 5, 3, 5, 4, 5, 2)[index % 8]
        comment = ('沟通及时，服务事项交接清楚。' if rating >= 4
                   else '希望出发前确认到达时段，方便提前开门。')
        following = rating < 4 and index % 3 != 0
        source = 'phone_followup' if index % 7 == 0 else 'online'
        db.execute("""
            INSERT INTO service_feedback(
                order_id,rating,comment,created_at,followup_status,followup_note,followed_at,source,reviewer_role,recorder_id
            ) VALUES(?,?,?,?,?,?,?,?,?,?)
        """, (
            oid, rating, comment, event_times['confirm'],
            'following' if following else 'pending',
            '已电话回访核实，将在下次预约前提前确认到达时段。' if following else '',
            event_times['confirm'] if following else None,
            source, req_role if req_role in ('elder', 'family') else 'elder',
            admin if source == 'phone_followup' else requester,
        ))
    messages = []
    if index % 5 == 1:
        messages.append(('community', requester, '上门前请先核对门牌和楼栋，谢谢。', event_times['create']))
        if 'approve' in event_times:
            messages.append(('community', admin, '已看到留言，安排人员时会一并提醒。', event_times['approve']))
    if worker and index % 4 == 1:
        messages.append((f'dispatch-{worker}', admin, '请按工单时间上门，出发前查看安全卡与工具清单。', event_times['assign']))
        if 'accept' in event_times:
            messages.append((f'dispatch-{worker}', worker, '已接单，会提前确认服务细节。', event_times['accept']))
    if 'accept' in event_times and index % 5 == 3:
        messages.append((f'visit-{worker}', worker, '您好，我会按预约时间上门，请留意 6 位来访核验码。', event_times['accept']))
    db.executemany("""
        INSERT INTO order_chat_messages(order_id,thread_key,sender_id,request_id,body,created_at)
        VALUES(?,?,?,?,?,?)
    """, [(oid, thread, sender, f'{oid:024x}{seq:08x}', body, at)
          for seq, (thread, sender, body, at) in enumerate(messages)])


def occupied_slots(db):
    rows = db.execute("SELECT elder_id,worker_id,slot FROM orders WHERE status NOT IN ('rejected','cancelled')").fetchall()
    elders = {(row['elder_id'], row['slot']) for row in rows}
    workers = {(row['worker_id'], row['slot']) for row in rows if row['worker_id']}
    return elders, workers


def insert_order(db, values, events):
    oid = db.execute("""
        INSERT INTO orders(
            elder_id,requester_id,requester_role,service_id,slot,note,status,worker_id,
            created_at,updated_at,source_channel,priority,visit_code
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
    """, values).lastrowid
    seed_deliverables_for_order(db, oid, values[3])
    db.executemany("""
        INSERT INTO order_events(order_id,actor_id,action,new_status,old_status,note,happened_at)
        VALUES(?,?,?,?,?,?,?)
    """, [(oid, *event) for event in events])
    return oid


def start_batch(db, batch):
    db.execute('CREATE TABLE IF NOT EXISTS order_imports(name TEXT PRIMARY KEY)')
    return db.execute('SELECT 1 FROM order_imports WHERE name IN (?,?)', (batch,batch.replace('-v2','-v1'))).fetchone() is None


def check_seed_users(db):
    users = {r['username']: (r['id'], r['role']) for r in db.execute('SELECT id,username,role FROM users')}
    def require(options, role):
        for name in options:
            if name in users and users[name][1] == role: return users[name][0]
        raise RuntimeError('缺少 v2 初始四端演示账号，未导入。请使用独立的演示数据库。')
    return {1:require(('elder',),'elder'),2:require(('admin',),'admin'),3:require(('worker',),'worker'),4:require(('worker2',),'worker'),5:require(('family','resident'),'family'),6:require(('elder2',),'elder'),7:require(('family2','resident2'),'family')}


def populate(path):
    initialize(path)
    now = datetime.now(LOCAL_TIME)
    rng = Random(200)
    with database(path, write=True) as db:
        if not start_batch(db, BATCH):
            return 0
        ids = check_seed_users(db)
        admin = ids[2]
        workers = [ids[3], ids[4]]
        for fam_uid, person, address, zone, relationship in EXTRA_ELDERS:
            eid = db.execute('INSERT INTO elders(user_id,name,address,zone) VALUES(NULL,?,?,?)', (person, address, zone)).lastrowid
            db.execute(
                "INSERT INTO elder_access(user_id,elder_id,relationship,consent_status,can_book,can_view_health) VALUES(?,?,?,'active',1,1)",
                (ids[fam_uid], eid, relationship),
            )
            db.execute('INSERT INTO elder_visit_brief(elder_id) VALUES(?)', (eid,))
        elder_rows = db.execute('SELECT id, user_id FROM elders ORDER BY id').fetchall()
        services = [row for row in db.execute('SELECT id,name FROM services ORDER BY id') if row['name'] in SERVICE_DETAILS]
        used_elders, used_workers = occupied_slots(db)
        past = [now.date() - timedelta(days=i) for i in range(1, 106)]
        future = [now.date() + timedelta(days=i) for i in range(1, 29)]
        recent = past[:9]
        statuses = [status for status, count in STATUS_COUNTS.items() for _ in range(count)]
        rng.shuffle(statuses)
        today_count = 0
        for index, status in enumerate(statuses):
            erow = rng.choice(elder_rows)
            elder = erow['id']
            if erow['user_id'] and index % 3 == 0:
                requester, req_role, channel = erow['user_id'], 'elder', 'elder_web'
            elif index % 9 == 0:
                requester, req_role, channel = admin, 'admin', 'phone'
            else:
                fam = db.execute('SELECT user_id FROM elder_access WHERE elder_id=? LIMIT 1', (elder,)).fetchone()
                requester = fam['user_id'] if fam else ids[5]
                req_role, channel = 'family', 'family_web'
            service_id, service = rng.choice(services)
            worker = rng.choice(workers) if status in {'assigned', 'accepted', 'submitted', 'closed'} else None
            if status in {'submitted', 'closed', 'rejected', 'cancelled'}:
                candidates = recent if status == 'submitted' else past
                dates = rng.sample(candidates, k=len(candidates))
            else:
                dates = rng.sample(future, k=len(future))
                if today_count < 8:
                    dates.insert(0, now.date())
                    today_count += 1
            slot, key = choose_slot(rng, dates, elder, worker, used_elders, used_workers)
            created = min(slot, now) - timedelta(days=rng.randint(1, 4), minutes=rng.randrange(60))
            note, completed = rng.choice(SERVICE_DETAILS[service])
            outcome = 'failed' if index % 13 == 0 else ('partial' if index % 17 == 0 else 'completed')
            detail = (rng.choice(FAILED_DETAILS) if outcome == 'failed' else completed) if status in {'submitted', 'closed'} else ''
            events = order_events(status, requester, admin, worker, created, slot, note, detail)
            vcode = f'{100000 + (index * 7919) % 900000:06d}' if status in {'assigned', 'accepted', 'submitted'} else ''
            priority = 'urgent' if index % 19 == 0 else ('high' if index % 7 == 0 else 'normal')
            oid = insert_order(
                db,
                (elder, requester, req_role, service_id, key, note, status, worker,
                 iso_utc(created), events[-1][5], channel, priority, vcode),
                events,
            )
            add_related(db, oid, index, status, worker, requester, req_role, admin, events, detail, outcome)
        db.execute('INSERT INTO order_imports VALUES(?)', (BATCH,))
    return len(statuses)


def populate_new_services(path, more=False):
    initialize(path)
    now = datetime.now(LOCAL_TIME)
    rng = Random(36)
    req_role = 'family'
    statuses = ('pending', 'approved', 'assigned', 'accepted', 'submitted', 'closed')
    batch = MORE_SERVICES_BATCH if more else NEW_SERVICES_BATCH
    details = MORE_SERVICE_DETAILS if more else NEW_SERVICE_DETAILS
    if more:
        statuses += ('rejected', 'cancelled', 'pending', 'accepted', 'closed', 'closed')
    with database(path, write=True) as db:
        if not start_batch(db, batch):
            return 0
        ids = check_seed_users(db)
        requester, admin = ids[5], ids[2]
        elders = [row[0] for row in db.execute(
            'SELECT elder_id FROM elder_access WHERE user_id=? ORDER BY elder_id', (requester,)
        )]
        services = dict(db.execute('SELECT name,id FROM services'))
        used_elders, used_workers = occupied_slots(db)
        for service_index, (service, (note, completed)) in enumerate(details.items()):
            for status_index, status in enumerate(statuses):
                index = service_index * len(statuses) + status_index
                elder = elders[index % len(elders)]
                needs_worker = status in {'assigned', 'accepted', 'submitted', 'closed'}
                worker = ids[3 + (service_index + status_index) % 2] if needs_worker else None
                delivered = status in {'submitted', 'closed'}
                offset = service_index + 2 + (status_index // 6) * 4
                days = [now.date() - timedelta(days=day) for day in range(offset, 29)] if (delivered or status in {'rejected', 'cancelled'}) else [now.date() + timedelta(days=day) for day in range(offset, 29)]
                slot, key = choose_slot(rng, days, elder, worker, used_elders, used_workers)
                created = min(now, slot) - timedelta(days=2)
                detail = completed if delivered else ''
                events = order_events(status, requester, admin, worker, created, slot, note, detail)
                vcode = f'{200000 + (index * 3571) % 700000:06d}' if status in {'assigned', 'accepted', 'submitted'} else ''
                oid = insert_order(
                    db,
                    (elder, requester, req_role, services[service], key, note, status, worker,
                     iso_utc(created), events[-1][5], 'family_web', 'normal', vcode),
                    events,
                )
                add_related(db, oid, index, status, worker, requester, req_role, admin, events, detail, 'completed')
        db.execute('INSERT INTO order_imports VALUES(?)', (batch,))
    return len(details) * len(statuses)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--db', type=Path, default=None)
    batches = parser.add_mutually_exclusive_group()
    batches.add_argument('--new-services', action='store_true', help='填入首批六个新增服务的预约')
    batches.add_argument('--more-services', action='store_true', help='填入第二批六个新增服务的预约')
    args = parser.parse_args()
    args.db = args.db or default_database(BASE)
    count = populate_new_services(args.db, more=args.more_services) if args.new_services or args.more_services else populate(args.db)
    print(f'新增 {count} 条服务单。' if count else '本批服务单已存在。')
