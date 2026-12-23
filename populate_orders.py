"""Populate a local course database with one batch of related service records."""
import argparse
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from random import Random

from app import BASE, LOCAL_TIME, database, initialize

BATCH = 'community-orders-200-v1'
NEW_SERVICES_BATCH = 'new-service-orders-v1'
MORE_SERVICES_BATCH = 'additional-service-orders-v1'
STATUS_COUNTS = {
    'pending': 20, 'approved': 18, 'assigned': 18, 'accepted': 20,
    'submitted': 16, 'closed': 88, 'rejected': 10, 'cancelled': 10,
}
EXTRA_ELDERS = (
    ('resident', '林阿姨', '长青社区荷风苑 2 栋 402', '家属'),
    ('resident', '赵叔叔', '长青社区梧桐苑 5 栋 102', '家属'),
    ('resident', '顾奶奶', '长青社区松月苑 1 栋 303', '家属'),
    ('resident2', '沈奶奶', '长青社区荷风苑 4 栋 305', '家属'),
    ('resident2', '梁叔叔', '长青社区银杏苑 3 栋 201', '家属'),
    ('resident2', '周阿姨', '长青社区梧桐苑 1 栋 504', '家属'),
)
SERVICE_DETAILS = {
    '居家助洁': (
        ('主要清洁客厅和厨房，请从北门进小区。', '完成客厅和厨房清洁，离开前已确认物品摆放。'),
        ('需要整理玄关和地面，清洁用品已经备好。', '完成玄关整理和地面清洁，已请家属确认。'),
        ('厨房台面和餐厅地面需要清洁。', '完成台面和餐厅地面清洁，并将清洁用品放回。'),
    ),
    '生活代办': (
        ('需要协助取社区服务站寄存的物品。', '已协助领取并当面交接物品。'),
        ('希望协助递交社区活动报名表。', '已递交报名表，并向居民转达活动时间。'),
        ('需要代领社区活动材料并送到家里。', '已领取活动材料，并在约定地点完成交接。'),
    ),
    '关爱探访': (
        ('希望上门聊聊近况，门铃在入户门右边。', '完成探访，记录了居民提出的日常服务需求。'),
        ('请上门前联系家属，家属会协助开门。', '已与家属确认上门事项并完成探访。'),
        ('希望了解社区近期适合老年人的活动。', '完成探访，并向居民介绍了社区近期活动。'),
    ),
}
NEW_SERVICE_DETAILS = {
    '家具维修与换新': ('餐椅椅背有些松，请上门检查，顺便看一下柜门拉手。', '已紧固餐椅椅背和柜门拉手，居民确认可正常使用。'),
    '灯具维修与更换': ('床头灯不亮，家中备有同型号灯泡，请上门帮忙更换。', '已更换床头灯灯泡，现场确认照明正常。'),
    '上门事务咨询': ('想了解社区助餐登记需要哪些材料，请上门说明。', '已说明助餐登记流程，向居民留存材料清单。'),
    '家居适老化检查': ('希望查看走廊、洗手间和门槛，记录便于老人通行的改进项。', '已检查入户门槛和卫生间，向家属交接照明和防滑检查记录。'),
    '手机与设备使用协助': ('手机上的字太小，请帮忙调大字体并教老人接视频电话。', '已调大字体和来电音量，居民现场练习接听视频电话。'),
    '生活物资代购': ('请按清单代购纸巾、洗衣液和米，送到家里时核对票据。', '已按清单代购物品并送达，居民核对数量和票据无误。'),
}
MORE_SERVICE_DETAILS = {
    '上门理发': ('想修短两侧和后颈，请上门前联系家属。', '已按居民要求完成修剪和梳理，并清理碎发。'),
    '衣物与床品换洗': ('请帮忙更换主卧床单被套，把洗好的衣物晾在阳台。', '已更换床单被套，按居民要求整理并晾晒衣物。'),
    '社区助餐配送': ('社区餐点已预订一份午餐，请送到家门口。', '已领取并送达午餐一份，居民当面确认。'),
    '陪同社区活动': ('希望有人陪同参加邻里手工活动，结束后一起返回。', '已协助完成签到并陪同参加活动，活动结束后按约送回。'),
    '上门绿植养护': ('阳台有几盆绿植需要浇水和清理枯叶。', '已按居民指示浇水、清理枯叶并归置花盆。'),
    '快递收寄协助': ('有两个包裹在驿站，请帮忙取回并核对收件人。', '已领取两件包裹，并与居民当面核对签收。'),
}
ELDER_PROFILES = (
    (1,'陈阿姨','陈秀兰','女',72,'子女'),
    (1,'陈叔叔','陈建华','男',75,'子女'),
    (5,'吴叔叔','吴启明','男',74,'子女'),
    (1,'林阿姨','林惠琴','女',69,'外甥辈'),
    (1,'赵叔叔','赵文清','男',77,'侄辈'),
    (1,'顾奶奶','顾玉芳','女',89,'孙辈'),
    (5,'沈奶奶','沈桂英','女',86,'孙辈'),
    (5,'梁叔叔','梁国平','男',73,'外甥辈'),
    (5,'周阿姨','周静敏','女',70,'侄辈'),
)
ELDER_DETAIL_EXAMPLES = {
    '陈秀兰':('长青社区纺织厂','已婚','本市城区','日常生活可自理，外出时使用手杖。','上门前请先电话联系。'),
    '陈建华':('长青社区机械厂','已婚','本市城区','可独立行走，上下楼时需要扶栏杆。','上门时从小区南门进入。'),
    '吴启明':('银杏社区物资站','已婚','邻市','可独立完成日常活动，久站容易疲劳。','家属通常周末探望。'),
    '林惠琴':('长青社区商店','丧偶','本市城区','日常活动可自理，听力欠佳。','按门铃后请稍等。'),
    '赵文清':('长青社区维修站','已婚','外省','外出时使用手杖，适合短距离步行。','预约变更可先联系家属。'),
    '顾玉芳':('长青社区幼儿园','丧偶','本市城区','室内使用助行器，外出需要陪同。','家属可协助安排上门时间。'),
    '沈桂英':('银杏社区供销社','丧偶','本市城区','日常起居部分需要协助。','优先安排在上午。'),
    '梁国平':('银杏社区运输站','已婚','邻市','日常生活可自理，步行速度较慢。','服务前请确认到达时间。'),
    '周静敏':('银杏社区文化站','已婚','本市城区','日常生活可自理。','午休期间请提前电话确认。'),
}
FAILED_DETAILS = (
    '到达后未能联系服务对象，已向社区反馈并告知家属。',
    '居民临时外出，本次未能完成，已记录后续预约需求。',
    '楼栋临时停止出入，已反馈社区并说明受阻情况。',
)


def iso_utc(value):
    return value.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def order_events(status, resident, admin, worker, created, slot, note, visit_detail):
    events = []

    def record(actor, action, new, at, detail=''):
        old = events[-1][2] if events else None
        events.append((actor, action, new, old, detail, iso_utc(at)))

    record(resident, 'create', 'pending', created, note)
    if status == 'rejected':
        record(admin, 'reject', status, created+timedelta(minutes=50), '服务地点需要补充，请核对后重新提交。')
    elif status == 'cancelled':
        record(resident, 'cancel', status, created+timedelta(minutes=20), '家属已另行安排，取消本次预约。')
    elif status != 'pending':
        record(admin, 'approve', 'approved', created+timedelta(minutes=35))
        if worker:
            record(admin, 'assign', 'assigned', created+timedelta(minutes=65))
            if status != 'assigned':
                record(worker, 'accept', 'accepted', created+timedelta(minutes=90))
            if visit_detail:
                record(worker, 'visit', 'submitted', slot+timedelta(minutes=30), visit_detail)
                if status == 'closed':
                    record(resident, 'confirm', 'closed', slot+timedelta(hours=2))
    return events


def choose_slot(rng, days, elder, worker, used_elders, used_workers):
    for day in days:
        hours = list(range(8, 18))
        rng.shuffle(hours)
        for hour in hours:
            slot = datetime.combine(day, time(hour), LOCAL_TIME)
            key = slot.strftime('%Y-%m-%dT%H:%M')
            if (elder,key) in used_elders or (worker and (worker,key) in used_workers):
                continue
            used_elders.add((elder,key))
            if worker:
                used_workers.add((worker,key))
            return slot, key
    raise RuntimeError('可用预约时段不足，未导入这一批服务记录。')


def add_related(db, oid, index, status, worker, resident, admin, events, detail, outcome):
    event_times = {event[1]:event[5] for event in events}
    if detail:
        db.execute('INSERT INTO visits VALUES(?,?,?,?,?)', (oid,worker,outcome,detail,event_times['visit']))
    if status == 'closed' and outcome == 'completed' and index % 5 != 0:
        rating = (5,4,5,3,5,4,5,2)[index % 8]
        comment = ('沟通及时，服务事项交接清楚。' if rating >= 4
                   else '希望出发前确认到达时段，方便家属安排。')
        following = rating < 4 and index % 3 != 0
        db.execute("""
            INSERT INTO service_feedback(order_id,rating,comment,created_at,followup_status,followup_note,followed_at)
            VALUES(?,?,?,?,?,?,?)
        """, (oid,rating,comment,event_times['confirm'],'following' if following else 'pending',
              '已联系家属了解情况，将在下次预约前再次确认到达时段。' if following else '',
              event_times['confirm'] if following else None))
    messages = []
    if index % 5 == 1:
        messages.append(('community',resident,'上门前请先核对门牌和楼栋，谢谢。',event_times['create']))
        if 'approve' in event_times:
            messages.append(('community',admin,'已看到留言，安排人员时会一并提醒。',event_times['approve']))
    if worker and index % 4 == 1:
        messages.append((f'dispatch-{worker}',admin,'请按工单时间上门，出发前和居民确认。',event_times['assign']))
        if 'accept' in event_times:
            messages.append((f'dispatch-{worker}',worker,'已接单，会提前确认服务细节。',event_times['accept']))
    if 'accept' in event_times and index % 5 == 3:
        messages.append((f'visit-{worker}',worker,'您好，我会按预约时间上门，届时请留意消息。',event_times['accept']))
    db.executemany("""
        INSERT INTO order_chat_messages(order_id,thread_key,sender_id,request_id,body,created_at)
        VALUES(?,?,?,?,?,?)
    """, [(oid,thread,sender,f'{oid:024x}{seq:08x}',body,at)
          for seq,(thread,sender,body,at) in enumerate(messages)])


def occupied_slots(db):
    rows = db.execute("""
        SELECT elder_id,worker_id,slot FROM orders WHERE status NOT IN ('rejected','cancelled')
    """).fetchall()
    elders = {(row['elder_id'],row['slot']) for row in rows}
    workers = {(row['worker_id'],row['slot']) for row in rows if row['worker_id']}
    return elders, workers


def insert_order(db, values, events):
    oid = db.execute("""
        INSERT INTO orders(elder_id,requester_id,service_id,slot,note,status,worker_id,created_at,updated_at)
        VALUES(?,?,?,?,?,?,?,?,?)
    """, (*values,events[-1][5])).lastrowid
    db.executemany("""
        INSERT INTO order_events(order_id,actor_id,action,new_status,old_status,note,happened_at)
        VALUES(?,?,?,?,?,?,?)
    """, [(oid,*event) for event in events])
    return oid


def start_batch(db, batch):
    db.execute('CREATE TABLE IF NOT EXISTS order_imports(name TEXT PRIMARY KEY)')
    return db.execute('SELECT 1 FROM order_imports WHERE name=?', (batch,)).fetchone() is None


def check_seed_users(db):
    roles = dict(db.execute('SELECT id,role FROM users WHERE id BETWEEN 1 AND 5'))
    if roles != {1:'resident', 2:'admin', 3:'worker', 4:'worker', 5:'resident'}:
        raise RuntimeError('缺少课程项目的初始账号，未导入服务记录。')


def populate(path):
    initialize(path)
    now = datetime.now(LOCAL_TIME)
    rng = Random(200)
    with database(path, write=True) as db:
        if not start_batch(db, BATCH):
            return 0
        residents = ('resident','resident2')
        # Use seeded IDs so editing a login name does not break the import.
        users = {'resident':1, 'admin':2, 'worker':3, 'worker2':4, 'resident2':5}
        check_seed_users(db)
        admin = users['admin']
        workers = [users['worker'],users['worker2']]
        elders = {users[name]:[row[0] for row in db.execute(
            'SELECT elder_id FROM elder_access WHERE user_id=? ORDER BY elder_id', (users[name],)
        )] for name in residents}
        for name, person, address, relationship in EXTRA_ELDERS:
            uid = users[name]
            eid = db.execute('INSERT INTO elders(name,address) VALUES(?,?)', (person,address)).lastrowid
            db.execute('INSERT INTO elder_access VALUES(?,?,?)', (uid,eid,relationship))
            elders[uid].append(eid)
        db.execute("""
            UPDATE elders SET address=replace(address,'演示社区','长青社区')
            WHERE id IN (1,2,3) AND address IN
                ('演示社区长青楼 2 单元 301','演示社区银杏楼 1 单元 202','演示社区长青楼 1 单元 102')
        """)
        services = [row for row in db.execute('SELECT id,name FROM services ORDER BY id')
                    if row['name'] in SERVICE_DETAILS]
        used_elders, used_workers = occupied_slots(db)
        past = [now.date()-timedelta(days=i) for i in range(1,106)]
        future = [now.date()+timedelta(days=i) for i in range(1,29)]
        recent = past[:9]
        statuses = [status for status,count in STATUS_COUNTS.items() for _ in range(count)]
        rng.shuffle(statuses)
        today_count = 0
        for index,status in enumerate(statuses):
            resident = users[rng.choices(residents,weights=(65,35),k=1)[0]]
            elder = rng.choice(elders[resident])
            service_id, service = rng.choice(services)
            worker = rng.choice(workers) if status in {'assigned','accepted','submitted','closed'} else None
            if status in {'submitted','closed','rejected','cancelled'}:
                candidates = recent if status == 'submitted' else past
                dates = rng.sample(candidates, k=len(candidates))
            else:
                dates = rng.sample(future, k=len(future))
                if today_count < 8:
                    dates.insert(0,now.date())
                    today_count += 1
            slot, key = choose_slot(rng,dates,elder,worker,used_elders,used_workers)
            created = min(slot,now)-timedelta(days=rng.randint(1,4),minutes=rng.randrange(60))
            note, completed = rng.choice(SERVICE_DETAILS[service])
            outcome = 'failed' if index % 11 == 0 else 'completed'
            detail = (rng.choice(FAILED_DETAILS) if outcome == 'failed' else completed) if status in {'submitted','closed'} else ''
            events = order_events(status,resident,admin,worker,created,slot,note,detail)
            oid = insert_order(db, (elder,resident,service_id,key,note,status,worker,iso_utc(created)), events)
            add_related(db,oid,index,status,worker,resident,admin,events,detail,outcome)
        db.execute('INSERT INTO order_imports VALUES(?)', (BATCH,))
    return len(statuses)


def populate_elder_profiles(db):
    for number, (resident, name, full_name, gender, age, relationship) in enumerate(ELDER_PROFILES, 1):
        elder = db.execute("""
            SELECT e.id FROM elders e JOIN elder_access a ON a.elder_id=e.id
            WHERE a.user_id=? AND e.name=?
        """, (resident, name)).fetchone()
        if elder is None:
            continue
        elder_id = elder['id']
        demo_phone = f'000-0000-{number:04d}'
        inserted = db.execute("""
            INSERT INTO elder_profiles(elder_id,full_name,gender,age,phone) VALUES(?,?,?,?,?)
            ON CONFLICT(elder_id) DO NOTHING
        """, (elder_id,full_name,gender,age,demo_phone))
        if inserted.rowcount:
            db.execute("""
                UPDATE elder_access SET relationship=? WHERE user_id=? AND elder_id=? AND relationship='家属'
            """, (relationship,resident,elder_id))
        employer, marital, location, health, notes = ELDER_DETAIL_EXAMPLES[full_name]
        db.execute("""
            INSERT INTO elder_profile_details
                (elder_id,identity_number,former_employer,marital_status,children_location,health_status,notes)
            SELECT elder_id,?,?,?,?,?,? FROM elder_profiles
            WHERE elder_id=? AND full_name=? AND phone=?
            ON CONFLICT(elder_id) DO NOTHING
        """, (f'DEMO-{number:04d}',employer,marital,location,health,'课程演示资料。'+notes,
              elder_id,full_name,demo_phone))


def populate_new_services(path, more=False):
    initialize(path)
    now = datetime.now(LOCAL_TIME)
    rng = Random(36)
    resident, admin = 1, 2
    statuses = ('pending', 'approved', 'assigned', 'accepted', 'submitted', 'closed')
    batch = MORE_SERVICES_BATCH if more else NEW_SERVICES_BATCH
    details = MORE_SERVICE_DETAILS if more else NEW_SERVICE_DETAILS
    if more:
        statuses += ('rejected','cancelled','pending','accepted','closed','closed')
    with database(path, write=True) as db:
        check_seed_users(db)
        if more:
            populate_elder_profiles(db)
        if not start_batch(db, batch):
            return 0
        elders = [row[0] for row in db.execute(
            'SELECT elder_id FROM elder_access WHERE user_id=? ORDER BY elder_id', (resident,)
        )]
        if not elders:
            raise RuntimeError('居民账号尚未关联服务对象，未导入新项目预约。')
        services = dict(db.execute('SELECT name,id FROM services'))
        used_elders, used_workers = occupied_slots(db)
        for service_index, (service, (note, completed)) in enumerate(details.items()):
            for status_index, status in enumerate(statuses):
                index = service_index*len(statuses)+status_index
                elder = elders[index % len(elders)]
                needs_worker = status in {'assigned','accepted','submitted','closed'}
                worker = 3+(service_index+status_index)%2 if needs_worker else None
                delivered = status in {'submitted','closed'}
                offset = service_index+2+(status_index//6)*4
                if delivered or status in {'rejected','cancelled'}:
                    days = [now.date()-timedelta(days=day) for day in range(offset,29)]
                else:
                    days = [now.date()+timedelta(days=day) for day in range(offset,29)]
                slot, key = choose_slot(rng,days,elder,worker,used_elders,used_workers)
                created = min(now,slot)-timedelta(days=2)
                detail = completed if delivered else ''
                events = order_events(status,resident,admin,worker,created,slot,note,detail)
                oid = insert_order(db,(elder,resident,services[service],key,note,status,worker,iso_utc(created)),events)
                add_related(db,oid,index,status,worker,resident,admin,events,detail,'completed')
        db.execute('INSERT INTO order_imports VALUES(?)', (batch,))
    return len(details)*len(statuses)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--db', type=Path, default=BASE/'data'/'eldercare.sqlite3')
    batches = parser.add_mutually_exclusive_group()
    batches.add_argument('--new-services', action='store_true', help='填入首批六个新增服务的预约')
    batches.add_argument('--more-services', action='store_true', help='填入第二批六个新增服务的预约和老人资料')
    args = parser.parse_args()
    count = populate_new_services(args.db, more=args.more_services) if args.new_services or args.more_services else populate(args.db)
    print(f'新增 {count} 条服务单。' if count else '本批服务单已存在。')
