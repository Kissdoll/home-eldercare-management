CREATE TABLE IF NOT EXISTS service_feedback (
    order_id INTEGER PRIMARY KEY REFERENCES orders(id),
    rating INTEGER NOT NULL CHECK(typeof(rating) = 'integer' AND rating BETWEEN 1 AND 5),
    comment TEXT NOT NULL DEFAULT '' CHECK(length(comment) <= 500),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    followup_status TEXT NOT NULL DEFAULT 'pending'
        CHECK(followup_status IN ('pending','following','resolved')),
    followup_note TEXT NOT NULL DEFAULT '' CHECK(length(followup_note) <= 500),
    followed_at TEXT,
    source TEXT NOT NULL DEFAULT 'online' CHECK(source IN ('online','phone_followup')),
    reviewer_role TEXT NOT NULL DEFAULT 'elder',
    recorder_id INTEGER REFERENCES users(id)
);
CREATE INDEX IF NOT EXISTS feedback_by_date ON service_feedback(created_at, order_id);
