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

CREATE TABLE IF NOT EXISTS care_preferences (
    elder_id INTEGER PRIMARY KEY REFERENCES elders(id) ON DELETE CASCADE,
    quiet_from TEXT DEFAULT '', quiet_to TEXT DEFAULT '', emergency TEXT DEFAULT '',
    living_alone INTEGER DEFAULT 0, enrolled TEXT DEFAULT (date('now','+8 hours'))
);
CREATE TABLE IF NOT EXISTS arrival_checks (
    order_id INTEGER PRIMARY KEY REFERENCES orders(id) ON DELETE CASCADE,
    actor INTEGER REFERENCES users(id), method TEXT, note TEXT, checked TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS brief_reads (
    id INTEGER PRIMARY KEY, elder_id INTEGER REFERENCES elders(id) ON DELETE CASCADE,
    actor INTEGER REFERENCES users(id), order_id INTEGER REFERENCES orders(id) ON DELETE CASCADE,
    seen TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS complaint_reply (
    complaint_id INTEGER PRIMARY KEY REFERENCES complaints(id) ON DELETE CASCADE, answer TEXT
);
CREATE TABLE IF NOT EXISTS plan_changes (
    plan_id INTEGER REFERENCES recurring_plans(id) ON DELETE CASCADE,
    original TEXT, replacement TEXT, PRIMARY KEY(plan_id,original)
);
CREATE TABLE IF NOT EXISTS observations (
    order_id INTEGER PRIMARY KEY REFERENCES orders(id) ON DELETE CASCADE,
    flags TEXT, recorded TEXT DEFAULT CURRENT_TIMESTAMP, followup TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS expense_cards (
    id INTEGER PRIMARY KEY, order_id INTEGER REFERENCES orders(id) ON DELETE CASCADE,
    worker_id INTEGER REFERENCES users(id), kind TEXT, description TEXT, cents INTEGER,
    receipt TEXT DEFAULT '', accepted_by INTEGER REFERENCES users(id), created TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS care_calls (
    id INTEGER PRIMARY KEY, elder_id INTEGER REFERENCES elders(id) ON DELETE CASCADE,
    actor INTEGER REFERENCES users(id), note TEXT, called TEXT DEFAULT CURRENT_TIMESTAMP
);


CREATE TABLE IF NOT EXISTS subsidy_reviews (
    elder_id INTEGER REFERENCES elders(id) ON DELETE CASCADE, month TEXT,
    status TEXT CHECK(status IN ('符合','不符合','待核实')), actor INTEGER REFERENCES users(id),
    reviewed TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(elder_id,month)
);
CREATE TABLE IF NOT EXISTS disputed_expenses (
    card_id INTEGER PRIMARY KEY REFERENCES expense_cards(id) ON DELETE CASCADE,
    actor INTEGER REFERENCES users(id), recorded TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS service_suggestions (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    category TEXT NOT NULL CHECK(category IN ('产品建议','服务建议','其他建议')),
    content TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE IF NOT EXISTS team_dispatch_posts (
    id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    posted_by INTEGER NOT NULL REFERENCES users(id),
    slot TEXT NOT NULL,
    duration_hours INTEGER NOT NULL,
    deadline_at TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'open' CHECK(state IN ('open','claimed','direct','closed')),
    resolved_by INTEGER REFERENCES users(id)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_open_dispatch_post
    ON team_dispatch_posts(order_id) WHERE state='open';

CREATE TABLE IF NOT EXISTS team_dispatch_reads (
    worker_id INTEGER PRIMARY KEY REFERENCES users(id),
    last_dispatch_id INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS team_messages (
    id INTEGER PRIMARY KEY,
    sender_id INTEGER NOT NULL REFERENCES users(id),
    body TEXT NOT NULL,
    dispatch_id INTEGER UNIQUE REFERENCES team_dispatch_posts(id),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);

CREATE TABLE IF NOT EXISTS worker_attendance (
    day TEXT NOT NULL,
    worker_id INTEGER NOT NULL REFERENCES users(id),
    status TEXT NOT NULL CHECK(status IN ('present','leave','absent')),
    recorded_by INTEGER NOT NULL REFERENCES users(id),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    PRIMARY KEY(day, worker_id)
);

CREATE TABLE IF NOT EXISTS admin_activity (
    id INTEGER PRIMARY KEY,
    actor_id INTEGER NOT NULL REFERENCES users(id),
    kind TEXT NOT NULL,
    subject TEXT NOT NULL DEFAULT '',
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
CREATE INDEX IF NOT EXISTS admin_activity_by_actor ON admin_activity(actor_id,id);
CREATE INDEX IF NOT EXISTS admin_activity_by_subject ON admin_activity(kind,subject,id);
