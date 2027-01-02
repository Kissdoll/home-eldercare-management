"""Non-destructive v1 data upgrade. Keep IDs and original course demo database."""
from pathlib import Path
import sqlite3
from contextlib import closing
import secrets
from datetime import datetime, timedelta, timezone
from backend.v2_features import generate_visit_code, seed_deliverables_for_order

TABLES = ('users','elders','elder_access','services','orders','visits','order_events','service_feedback')


def sql_file(db, root, name):
    # executescript commits an existing transaction; execute complete statements instead.
    statement = ''
    for line in (root / name).read_text(encoding='utf-8').splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            db.execute(statement)
            statement = ''
    if statement.strip() and not statement.strip().startswith('--'):
        raise RuntimeError(f'Incomplete SQL in {name}')


def table_exists(db, table):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone())


def columns(db, table):
    return [r[1] for r in db.execute(f'PRAGMA table_info("{table}")')]


def is_legacy(db):
    return table_exists(db, 'users') and 'requester_role' not in columns(db, 'orders')


def backup_database(source, destination):
    """SQLite online backup also includes WAL contents; never copy an active raw file."""
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = destination.with_name(destination.name + '.' + secrets.token_hex(5) + '.tmp')
    try:
        with closing(sqlite3.connect(Path(source).resolve().as_uri() + '?mode=ro', uri=True)) as old:
            with closing(sqlite3.connect(temp)) as target:
                old.backup(target)
        temp.replace(destination)
    finally:
        temp.unlink(missing_ok=True)


def default_database(root):
    legacy = root / 'data' / 'eldercare.sqlite3'
    upgraded = root / 'data' / 'eldercare_v2.sqlite3'
    if legacy.exists() and not upgraded.exists():
        backup_database(legacy, upgraded)
    return upgraded


def _demo_additions(db, root):
    # Never create default-password accounts attached to legacy personal records.
    # Only the untouched built-in demo accounts are eligible for independent synthetic examples.
    demo = sqlite3.connect(':memory:')
    demo.row_factory = sqlite3.Row
    try:
        for file in ('schema.sql','profile.sql','feedback.sql','chat.sql','v2_extensions.sql','service_catalog.sql','seed.sql'):
            sql_file(demo, root / 'database', file)
        existing = {r['username']:r for r in db.execute('SELECT * FROM users')}
        required = {'resident','resident2','admin','worker','worker2'}
        if set(existing) != required:
            return
        # Known v1 fixture salts and hashes are matched to original v1 seed, not merely user names.
        for name, ref_id in {'resident':1,'resident2':5,'admin':2,'worker':3,'worker2':4}.items():
            ref = demo.execute('SELECT salt,password_hash FROM users WHERE id=?',(ref_id,)).fetchone()
            if any(existing[name][k] != ref[k] for k in ('salt','password_hash')):
                return
        worker_map = {}
        for name in ('worker','worker2'):
            ref = demo.execute('SELECT wp.* FROM worker_profiles wp JOIN users u ON u.id=wp.user_id WHERE u.username=?',(name,)).fetchone()
            wid=existing[name]['id']; worker_map[ref['user_id']]=wid
            fields=[k for k in ref.keys() if k!='user_id']
            db.execute('INSERT OR IGNORE INTO worker_profiles(user_id,'+','.join(fields)+') VALUES('+','.join('?' for _ in range(len(fields)+1))+')',(wid,*[ref[k] for k in fields]))
        for uname, fam in (('elder','resident'),('elder2','resident2')):
            u=demo.execute('SELECT * FROM users WHERE username=?',(uname,)).fetchone()
            uid=db.execute('INSERT INTO users(username,name,role,salt,password_hash) VALUES(?,?,?,?,?)',(u['username'],u['name'],u['role'],u['salt'],u['password_hash'])).lastrowid
            e=demo.execute('SELECT * FROM elders WHERE user_id=?',(u['id'],)).fetchone()
            eid=db.execute('INSERT INTO elders(user_id,name,address,zone) VALUES(?,?,?,?)',(uid,e['name']+'（体验）',e['address'],e['zone'])).lastrowid
            # Only synthetic fixture data belongs to the new public demo role.
            for table, key, old_id, new_id in [('user_profiles','user_id',u['id'],uid),('elder_profiles','elder_id',e['id'],eid),('elder_visit_brief','elder_id',e['id'],eid)]:
                row=demo.execute(f'SELECT * FROM {table} WHERE {key}=?',(old_id,)).fetchone()
                if row:
                    values=dict(row); values[key]=new_id
                    if 'preferred_worker_id' in values:
                        values['preferred_worker_id']=worker_map.get(values['preferred_worker_id'])
                    db.execute(f'INSERT INTO {table}('+','.join(values)+') VALUES('+','.join('?' for _ in values)+')',tuple(values.values()))
            db.execute("INSERT INTO elder_access(user_id,elder_id,relationship,consent_status,can_book,can_view_health) VALUES(?,?,'家属','active',1,1)",(existing[fam]['id'],eid))
    finally:
        demo.close()


def migrate_v1(db, root):
    """Transaction rebuild of only changed tables, including preservation of every legacy ID."""
    if not is_legacy(db):
        return False
    db.execute('PRAGMA foreign_keys=OFF')
    db.execute('PRAGMA legacy_alter_table=ON')
    db.execute('BEGIN IMMEDIATE')
    try:
        renamed=[]
        for table in TABLES:
            if not table_exists(db, table):
                continue
            old='_legacy_'+table
            db.execute(f'ALTER TABLE "{table}" RENAME TO "{old}"')
            indexes=db.execute("SELECT name FROM sqlite_master WHERE type='index' AND tbl_name=? AND sql IS NOT NULL",(old,)).fetchall()
            for index in indexes:
                db.execute('DROP INDEX "'+index[0].replace('"','""')+'"')
            renamed.append(table)
        for file in ('schema.sql','profile.sql','feedback.sql','chat.sql','v2_extensions.sql'):
            sql_file(db, root / 'database', file)
        for table in renamed:
            old='_legacy_'+table
            fields=[c for c in columns(db,table) if c in columns(db,old)]
            expr=[f'"{c}"' for c in fields]
            extras={}
            if table=='users':
                expr[fields.index('role')]="CASE role WHEN 'resident' THEN 'family' ELSE role END"
            if table=='orders':
                extras={'requester_role':"COALESCE((SELECT role FROM users WHERE id=requester_id),'family')",'source_channel':"'family_web'",'confirmed_by_role':"CASE WHEN status='closed' THEN 'family' ELSE '' END"}
            if table=='service_feedback':
                extras={'reviewer_role':"'family'"}
            names=fields+list(extras); selections=expr+list(extras.values())
            db.execute(f'INSERT INTO "{table}" ('+','.join(names)+') SELECT '+','.join(selections)+f' FROM "{old}"')
        for table in reversed(renamed):
            db.execute(f'DROP TABLE "_legacy_{table}"')
        sql_file(db, root / 'database', 'service_catalog.sql')
        # Historical records retain their original verdict and text, without inventing details.
        for order in db.execute('SELECT o.id,o.service_id,o.custom_service_name,o.status,v.outcome FROM orders o LEFT JOIN visits v ON v.order_id=o.id').fetchall():
            seed_deliverables_for_order(db,order['id'],order['service_id'],order['custom_service_name'])
            if order['outcome']=='completed':
                db.execute("UPDATE order_deliverables SET status='done', note='沿用原履约完成记录' WHERE order_id=?",(order['id'],))
            if order['outcome']=='failed':
                db.execute("UPDATE order_deliverables SET status='incomplete', note='沿用原未履约记录' WHERE order_id=?",(order['id'],))
            if order['status'] in ('assigned','accepted','submitted') and order['outcome'] is None:
                db.execute('UPDATE orders SET visit_code=? WHERE id=?',(generate_visit_code(db),order['id']))
        _demo_additions(db, root)
        violations=db.execute('PRAGMA foreign_key_check').fetchall()
        if violations:
            raise RuntimeError('Legacy migration foreign-key violation; no data committed')
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.execute('PRAGMA legacy_alter_table=OFF')
        db.execute('PRAGMA foreign_keys=ON')
    return True


LOCAL_EXAMPLES_MARKER = 'unified-8780-v2-examples-20261226'


def seed_local_demo_examples(db, root):
    """Add the six v2 example workflows and a plan to a verified migrated demo only.

    Existing legacy rows are never overwritten. Do not run for real/custom accounts,
    fresh v2 seed databases, or databases whose built-in credentials were changed.
    Caller supplies a write transaction.
    """
    if not table_exists(db, 'users') or is_legacy(db):
        return 0
    if table_exists(db, 'app_migrations') and db.execute('SELECT 1 FROM app_migrations WHERE name=?',(LOCAL_EXAMPLES_MARKER,)).fetchone():
        return 0
    users={row['username']:row for row in db.execute('SELECT * FROM users')}
    user_names={1:'elder',2:'admin',3:'worker',4:'worker2',5:'resident',6:'elder2',7:'resident2'}
    if set(users)!=set(user_names.values()):
        return 0
    # Only use the independently created synthetic elder profiles in the prior migration.
    elder_map={}
    for ref_id, name in ((1,'elder'),(2,'elder2')):
        row=db.execute('SELECT id,name FROM elders WHERE user_id=?',(users[name]['id'],)).fetchone()
        if row is None or not row['name'].endswith('（体验）'):
            return 0
        elder_map[ref_id]=row['id']
    reference=sqlite3.connect(':memory:'); reference.row_factory=sqlite3.Row
    try:
        for file in ('schema.sql','profile.sql','feedback.sql','chat.sql','v2_extensions.sql','service_catalog.sql','seed.sql'):
            sql_file(reference, root / 'database', file)
        # v1 family accounts used the salt/hash of reference users 1 and 5.
        for name,ref_id in {'resident':1,'resident2':5,'admin':2,'worker':3,'worker2':4,'elder':1,'elder2':6}.items():
            ref=reference.execute('SELECT salt,password_hash FROM users WHERE id=?',(ref_id,)).fetchone()
            if any(users[name][key]!=ref[key] for key in ('salt','password_hash')):
                return 0
        user_map={i:users[name]['id'] for i,name in user_names.items()}
        db.execute('CREATE TABLE IF NOT EXISTS app_migrations(name TEXT PRIMARY KEY)')
        old=reference.execute('SELECT * FROM elders WHERE id=3').fetchone()
        eid=db.execute('INSERT INTO elders(user_id,name,address,zone) VALUES(NULL,?,?,?)',(old['name']+'（新版体验）',old['address'],old['zone'])).lastrowid
        elder_map[3]=eid
        db.execute("INSERT INTO elder_access(user_id,elder_id,relationship,consent_status,can_book,can_view_health) VALUES(?,?,'子女','pending_verify',1,1)",(user_map[5],eid))
        for table in ('elder_profiles','elder_visit_brief'):
            row=reference.execute(f'SELECT * FROM {table} WHERE elder_id=3').fetchone()
            if row:
                data=dict(row);data['elder_id']=eid
                if 'preferred_worker_id' in data: data['preferred_worker_id']=user_map.get(data['preferred_worker_id'])
                db.execute(f'INSERT INTO {table}('+','.join(data)+') VALUES('+','.join('?' for _ in data)+')',tuple(data.values()))
        today=datetime.now(timezone(timedelta(hours=8))).date()
        now=datetime.now(timezone.utc)
        def stamp(dt): return dt.strftime('%Y-%m-%dT%H:%M:%SZ')
        def service_id(refid):
            name=reference.execute('SELECT name FROM services WHERE id=?',(refid,)).fetchone()[0]
            return db.execute('SELECT id FROM services WHERE name=?',(name,)).fetchone()[0]
        for src in reference.execute('SELECT * FROM orders ORDER BY id').fetchall():
            elder=elder_map[src['elder_id']]; worker=user_map.get(src['worker_id']); requester=user_map[src['requester_id']]
            closed=src['status']=='closed'; offset={1:2,2:3,3:4,4:-2,5:2,6:2}[src['id']]
            # Choose a free slot without changing any existing bookings or workers’ assignments.
            selected=None
            for shift in range(25):
                date=today+timedelta(days=offset-shift if closed else offset+shift)
                slot=date.isoformat()+'T'+src['slot'][11:16]
                conflict=db.execute("SELECT 1 FROM orders WHERE slot=? AND status NOT IN ('cancelled','rejected') AND (elder_id=? OR worker_id=?)",(slot,elder,worker)).fetchone()
                if not conflict:
                    selected=slot;break
            if selected is None:
                raise RuntimeError('Cannot allocate a conflict-free v2 example slot')
            event_base=(datetime.fromisoformat(selected).replace(tzinfo=timezone(timedelta(hours=8))).astimezone(timezone.utc)-timedelta(days=1)) if closed else now-timedelta(minutes=10)
            code=generate_visit_code(db) if src['status'] in ('assigned','accepted') else ''
            oid=db.execute("INSERT INTO orders(elder_id,requester_id,requester_role,service_id,slot,note,status,worker_id,created_at,updated_at,source_channel,priority,visit_code,confirmed_by_role) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(elder,requester,src['requester_role'],service_id(src['service_id']),selected,'【新版体验】'+src['note'],src['status'],worker,stamp(event_base),stamp(event_base+timedelta(minutes=5)),src['source_channel'],src['priority'],code,src['confirmed_by_role'])).lastrowid
            for row in reference.execute('SELECT title,status,note FROM order_deliverables WHERE order_id=?',(src['id'],)):
                db.execute('INSERT INTO order_deliverables(order_id,title,status,note) VALUES(?,?,?,?)',(oid,row['title'],row['status'],row['note']))
            visit=reference.execute('SELECT * FROM visits WHERE order_id=?',(src['id'],)).fetchone()
            if visit:
                db.execute('INSERT INTO visits(order_id,worker_id,outcome,detail,pending_items,recorded_at) VALUES(?,?,?,?,?,?)',(oid,worker,visit['outcome'],visit['detail'],visit['pending_items'],stamp(event_base+timedelta(minutes=4))))
            for idx,row in enumerate(reference.execute('SELECT * FROM order_events WHERE order_id=? ORDER BY id',(src['id'],))):
                db.execute('INSERT INTO order_events(order_id,actor_id,action,old_status,new_status,note,happened_at) VALUES(?,?,?,?,?,?,?)',(oid,user_map[row['actor_id']],row['action'],row['old_status'],row['new_status'],row['note'],stamp(event_base+timedelta(seconds=30*idx))))
        plan=reference.execute('SELECT * FROM recurring_plans ORDER BY id LIMIT 1').fetchone()
        db.execute('INSERT INTO recurring_plans(elder_id,creator_id,service_id,weekdays,hour,start_date,end_date,note,status) VALUES(?,?,?,?,?,?,?,?,?)',(elder_map[plan['elder_id']],user_map[plan['creator_id']],service_id(plan['service_id']),plan['weekdays'],plan['hour'],(today+timedelta(days=1)).isoformat(),(today+timedelta(days=28)).isoformat(),'【新版体验】'+plan['note'],plan['status']))
        db.execute('INSERT INTO app_migrations(name) VALUES(?)',(LOCAL_EXAMPLES_MARKER,))
        return 6
    finally:
        reference.close()
