CREATE TABLE IF NOT EXISTS elder_visit_brief (
    elder_id INTEGER PRIMARY KEY REFERENCES elders(id),
    access_info TEXT NOT NULL DEFAULT '',
    mobility_level TEXT NOT NULL DEFAULT '',
    communication_pref TEXT NOT NULL DEFAULT '',
    preferred_worker_gender TEXT NOT NULL DEFAULT ''
        CHECK(preferred_worker_gender IN ('','男','女')),
    safety_risks TEXT NOT NULL DEFAULT '',
    preferred_worker_id INTEGER REFERENCES users(id),
    handover_note TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE IF NOT EXISTS worker_profiles (
    user_id INTEGER PRIMARY KEY REFERENCES users(id),
    gender TEXT NOT NULL DEFAULT '' CHECK(gender IN ('','男','女')),
    skills TEXT NOT NULL DEFAULT '',
    certificate_info TEXT NOT NULL DEFAULT '',
    cert_valid_until TEXT NOT NULL DEFAULT '',
    zone TEXT NOT NULL DEFAULT '长青片区',
    max_daily_orders INTEGER NOT NULL DEFAULT 6
);

CREATE TABLE IF NOT EXISTS order_deliverables (
    id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','done','incomplete')),
    note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS deliverables_by_order ON order_deliverables(order_id, id);

CREATE TABLE IF NOT EXISTS complaints (
    id INTEGER PRIMARY KEY,
    order_id INTEGER REFERENCES orders(id),
    reporter_id INTEGER NOT NULL REFERENCES users(id),
    reporter_role TEXT NOT NULL CHECK(reporter_role IN ('elder','family')),
    anonymous INTEGER NOT NULL DEFAULT 0 CHECK(anonymous IN (0,1)),
    category TEXT NOT NULL,
    content TEXT NOT NULL CHECK(length(content) BETWEEN 1 AND 800),
    status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','investigating','resolved')),
    handler_name TEXT NOT NULL DEFAULT '',
    deadline_at TEXT NOT NULL DEFAULT '',
    resolution_note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
CREATE INDEX IF NOT EXISTS complaints_by_status ON complaints(status, id DESC);
CREATE INDEX IF NOT EXISTS complaints_by_reporter ON complaints(reporter_id, id DESC);

CREATE TABLE IF NOT EXISTS elder_consent_events (
    id INTEGER PRIMARY KEY,
    elder_id INTEGER NOT NULL REFERENCES elders(id),
    family_id INTEGER NOT NULL REFERENCES users(id),
    actor_id INTEGER NOT NULL REFERENCES users(id),
    event TEXT NOT NULL CHECK(event IN ('add','update')),
    consent_status TEXT NOT NULL CHECK(consent_status IN ('active','revoked')),
    relationship TEXT NOT NULL,
    can_book INTEGER NOT NULL CHECK(can_book IN (0,1)),
    can_view_health INTEGER NOT NULL CHECK(can_view_health IN (0,1)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
