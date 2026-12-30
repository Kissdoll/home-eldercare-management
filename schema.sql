PRAGMA foreign_keys = ON;
CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('elder','family','admin','worker')),
    salt TEXT NOT NULL,
    password_hash TEXT NOT NULL
);
CREATE TABLE elders (
    id INTEGER PRIMARY KEY,
    user_id INTEGER UNIQUE REFERENCES users(id),
    name TEXT NOT NULL,
    address TEXT NOT NULL,
    zone TEXT NOT NULL DEFAULT '长青片区'
);
CREATE TABLE elder_access (
    user_id INTEGER NOT NULL REFERENCES users(id),
    elder_id INTEGER NOT NULL REFERENCES elders(id),
    relationship TEXT NOT NULL,
    consent_status TEXT NOT NULL DEFAULT 'active'
        CHECK(consent_status IN ('active','pending_elder','pending_verify','revoked')),
    can_book INTEGER NOT NULL DEFAULT 1 CHECK(can_book IN (0,1)),
    can_view_health INTEGER NOT NULL DEFAULT 1 CHECK(can_view_health IN (0,1)),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    PRIMARY KEY(user_id, elder_id)
);
CREATE TABLE services (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL,
    scope_included TEXT NOT NULL DEFAULT '',
    scope_excluded TEXT NOT NULL DEFAULT '',
    coverage_type TEXT NOT NULL DEFAULT '补贴服务',
    price_hint TEXT NOT NULL DEFAULT '参考价待确认',
    duration_min INTEGER NOT NULL DEFAULT 60,
    required_tools TEXT NOT NULL DEFAULT '',
    required_skill TEXT NOT NULL DEFAULT ''
);
CREATE TABLE recurring_plans (
    id INTEGER PRIMARY KEY,
    elder_id INTEGER NOT NULL REFERENCES elders(id),
    creator_id INTEGER NOT NULL REFERENCES users(id),
    service_id INTEGER NOT NULL REFERENCES services(id),
    weekdays TEXT NOT NULL,
    hour TEXT NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','paused','ended')),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
CREATE TABLE orders (
    id INTEGER PRIMARY KEY,
    elder_id INTEGER NOT NULL REFERENCES elders(id),
    requester_id INTEGER NOT NULL REFERENCES users(id),
    requester_role TEXT NOT NULL DEFAULT 'family' CHECK(requester_role IN ('elder','family','admin')),
    service_id INTEGER NOT NULL REFERENCES services(id),
    slot TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK(status IN
      ('pending','approved','assigned','accepted','submitted','closed','rejected','cancelled')),
    worker_id INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    custom_service_name TEXT NOT NULL DEFAULT '',
    custom_service_detail TEXT NOT NULL DEFAULT '',
    source_channel TEXT NOT NULL DEFAULT 'web'
        CHECK(source_channel IN ('web','elder_web','family_web','phone','window','home_visit','recurring')),
    priority TEXT NOT NULL DEFAULT 'normal' CHECK(priority IN ('urgent','high','normal')),
    assessment_basis TEXT NOT NULL DEFAULT '',
    offline_ref TEXT NOT NULL DEFAULT '',
    visit_code TEXT NOT NULL DEFAULT '',
    reassignment_plan TEXT NOT NULL DEFAULT '',
    confirmed_by_role TEXT NOT NULL DEFAULT '',
    reopen_count INTEGER NOT NULL DEFAULT 0,
    parent_order_id INTEGER REFERENCES orders(id),
    plan_id INTEGER REFERENCES recurring_plans(id),
    CHECK((status IN ('pending','approved','rejected','cancelled') AND worker_id IS NULL)
       OR (status IN ('assigned','accepted','submitted','closed') AND worker_id IS NOT NULL))
);
CREATE UNIQUE INDEX one_worker_per_slot ON orders(worker_id, slot)
    WHERE status IN ('assigned','accepted','submitted','closed');
CREATE UNIQUE INDEX one_elder_per_open_slot ON orders(elder_id, slot)
    WHERE status IN ('pending','approved','assigned','accepted','submitted','closed');
CREATE INDEX orders_by_requester ON orders(requester_id, updated_at);
CREATE INDEX orders_by_elder ON orders(elder_id, updated_at);
CREATE INDEX orders_by_worker ON orders(worker_id, updated_at);
CREATE INDEX orders_by_visit_code ON orders(visit_code) WHERE visit_code <> '';
CREATE TABLE visits (
    order_id INTEGER PRIMARY KEY REFERENCES orders(id),
    worker_id INTEGER NOT NULL REFERENCES users(id),
    outcome TEXT NOT NULL CHECK(outcome IN ('completed','partial','failed')),
    detail TEXT NOT NULL,
    pending_items TEXT NOT NULL DEFAULT '',
    recorded_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
CREATE TABLE order_events (
    id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    actor_id INTEGER NOT NULL REFERENCES users(id),
    action TEXT NOT NULL,
    old_status TEXT,
    new_status TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    happened_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
CREATE INDEX events_by_order ON order_events(order_id,id);
