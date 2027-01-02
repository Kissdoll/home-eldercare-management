"""Explicit, idempotent import of fictional complaints for the local course demo only."""
import argparse
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.migration import LOCAL_EXAMPLES_MARKER, sql_file, table_exists
from backend.v2_features import LOCAL_TIME

BASE = Path(__file__).resolve().parents[1]
MARKER = 'course-complaint-examples-20261229-v1'
PREFIX = '【课程演示】'

# Oldest to newest. No names, addresses, personal details, worker IDs or order IDs.
# (demo login, anonymous, category, status, text, response/note)
EXAMPLES = (
    ('family', 0, '代购物品或交接疑问', 'resolved', '代购清单缺少物品规格，希望能逐项核对。', '示例清单已补齐规格和数量。'),
    ('elder', 1, '沟通态度与隐私尊重', 'resolved', '希望上门沟通前先询问是否方便在门口交谈。', '示例服务流程已加入沟通地点确认步骤。'),
    ('family', 1, '迟到爽约或未通知换人', 'resolved', '预约时段发生调整后，希望通知里写清新的到访时间。', '示例调整通知已同时展示原时段和新时段。'),
    ('elder', 0, '服务质量与遗漏', 'resolved', '服务完成清单没有单列待补事项，复查起来不方便。', '示例清单新增待补事项栏，并说明后续确认方式。'),
    ('family', 1, '其他服务异议', 'investigating', '希望确认周末预约是否也能选择电话回访。', '正在核对周末回访安排。'),
    ('elder', 0, '代购物品或交接疑问', 'investigating', '纸质清单和页面上的物品顺序不同，不容易核对。', '正在逐项核对两种清单的排列方式。'),
    ('family', 0, '服务质量与遗漏', 'investigating', '服务摘要未区分已完成和待补项目，希望给出说明。', '正在核对摘要与示例交付清单。'),
    ('elder', 1, '迟到爽约或未通知换人', 'investigating', '更换到访时段后，想确认哪里能看到最新通知。', '正在核查时段变更后的通知入口。'),
    ('family', 0, '沟通态度与隐私尊重', 'open', '希望可自行选择用站内消息还是电话接收回访。', ''),
    ('elder', 1, '其他服务异议', 'open', '服务清单中的缩写不易读懂，希望补充通俗说明。', ''),
    ('family', 1, '代购物品或交接疑问', 'open', '希望代购清单能区分申请物品与实际送达物品。', ''),
    ('elder', 0, '服务质量与遗漏', 'open', '预约页面没有写明哪些用品需要自己准备，希望补全。', ''),
)


def demo_actors(db):
    """Fail closed unless the full seven-account cohort matches the shipped fixture.

    Compare the demo hashes inside SQLite. Never read profiles, ID cards, bookings,
    live credentials or existing complaints into the script.
    """
    if not all(table_exists(db, t) for t in ('users', 'complaints', 'orders')):
        raise ValueError('不是当前版本的课程演示库，未写入。')
    if db.execute('SELECT count(*) FROM users').fetchone()[0] != 7:
        raise ValueError('账号集合与内置课程样例不符，未写入。')
    migrated = bool(db.execute("SELECT 1 FROM users WHERE username='resident'").fetchone())
    if migrated and not (table_exists(db, 'app_migrations') and db.execute(
            'SELECT 1 FROM app_migrations WHERE name=?', (LOCAL_EXAMPLES_MARKER,)).fetchone()):
        raise ValueError('未找到原 8780 演示库的升级标记，未写入。')
    with closing(sqlite3.connect(':memory:')) as ref:
        for script in ('schema.sql', 'profile.sql', 'feedback.sql', 'chat.sql',
                       'v2_extensions.sql', 'service_catalog.sql', 'seed.sql'):
            sql_file(ref, BASE / 'database', script)
        ids = {}
        for login, display, role, salt, digest in ref.execute(
                'SELECT username,name,role,salt,password_hash FROM users'):
            target = login
            if migrated and login in ('family', 'family2'):
                # V1 course fixture had these original usernames and seed passwords.
                target, original = {'family': ('resident', 'elder'), 'family2': ('resident2', 'family')}[login]
                salt, digest = ref.execute('SELECT salt,password_hash FROM users WHERE username=?',
                                           (original,)).fetchone()
            matched = db.execute('SELECT id FROM users WHERE username=? AND name=? AND role=? '
                                 'AND salt=? AND password_hash=?', (target, display, role, salt, digest)).fetchone()
            if not matched:
                raise ValueError('内置课程账号与原始样例不符，未写入。')
            ids[login] = matched[0]
    return ids


def import_examples(db, *, apply=False):
    """Own the transaction. Return insert count (or dry-run count); marker and rows commit together."""
    if db.in_transaction:
        raise ValueError('请为导入提供未开启事务的独立连接。')
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('BEGIN IMMEDIATE' if apply else 'BEGIN')
    try:
        actors = demo_actors(db)
        if table_exists(db, 'app_migrations') and db.execute(
                'SELECT 1 FROM app_migrations WHERE name=?', (MARKER,)).fetchone():
            db.rollback()
            return 0
        if not apply:
            db.rollback()
            return len(EXAMPLES)
        now = datetime.now(timezone.utc)
        for idx, (role, anon, category, status, content, note) in enumerate(EXAMPLES):
            age = len(EXAMPLES) - idx
            created = now - timedelta(hours=age * 5)
            updated = created + timedelta(hours={'open': 0, 'investigating': 2, 'resolved': 6}[status])
            stamp = lambda dt: dt.strftime('%Y-%m-%dT%H:%M:%SZ')
            due = (created.astimezone(LOCAL_TIME).date() + timedelta(days=2)).isoformat()
            db.execute("""
                INSERT INTO complaints
                    (reporter_id, reporter_role, anonymous, category, content, status,
                     handler_name, deadline_at, resolution_note, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (actors[role], role, anon, category, PREFIX + content, status,
                      '课程演示专席' if note else '', due, PREFIX + note if note else '',
                      stamp(created), stamp(updated)))
        db.execute('CREATE TABLE IF NOT EXISTS app_migrations(name TEXT PRIMARY KEY)')
        db.execute('INSERT INTO app_migrations(name) VALUES(?)', (MARKER,))
        db.commit()
        return len(EXAMPLES)
    except BaseException:
        db.rollback()
        raise


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='为已核验的课程演示数据库追加虚构的保密投诉示例。默认只读检查。')
    parser.add_argument('--db', type=Path, required=True)
    parser.add_argument('--apply', action='store_true', help='在此演示数据库写入示例；建议先备份')
    args = parser.parse_args()
    try:
        with closing(sqlite3.connect(args.db.resolve().as_uri() +
                ('?mode=rw' if args.apply else '?mode=ro'), uri=True, timeout=20)) as conn:
            count = import_examples(conn, apply=args.apply)
            print(('本次新增' if args.apply else '只读检查：待新增') + f' {count} 条课程演示投诉。')
    except (ValueError, sqlite3.Error) as exc:
        parser.exit(1, str(exc) + '\n')
