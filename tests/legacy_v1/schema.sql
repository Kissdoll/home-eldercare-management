PRAGMA foreign_keys = ON;
CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('resident','admin','worker')),
    salt TEXT NOT NULL,
    password_hash TEXT NOT NULL
);
CREATE TABLE elders (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    address TEXT NOT NULL
);
CREATE TABLE elder_access (
    user_id INTEGER NOT NULL REFERENCES users(id),
    elder_id INTEGER NOT NULL REFERENCES elders(id),
    relationship TEXT NOT NULL,
    PRIMARY KEY(user_id, elder_id)
);
CREATE TABLE services (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL
);
CREATE TABLE orders (
    id INTEGER PRIMARY KEY,
    elder_id INTEGER NOT NULL REFERENCES elders(id),
    requester_id INTEGER NOT NULL REFERENCES users(id),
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
    CHECK((status IN ('pending','approved','rejected','cancelled') AND worker_id IS NULL)
       OR (status IN ('assigned','accepted','submitted','closed') AND worker_id IS NOT NULL))
);
CREATE UNIQUE INDEX one_worker_per_slot ON orders(worker_id, slot)
    WHERE status IN ('assigned','accepted','submitted','closed');
CREATE UNIQUE INDEX one_elder_per_open_slot ON orders(elder_id, slot)
    WHERE status IN ('pending','approved','assigned','accepted','submitted','closed');
CREATE INDEX orders_by_requester ON orders(requester_id, updated_at);
CREATE INDEX orders_by_worker ON orders(worker_id, updated_at);
CREATE TABLE visits (
    order_id INTEGER PRIMARY KEY REFERENCES orders(id),
    worker_id INTEGER NOT NULL REFERENCES users(id),
    outcome TEXT NOT NULL CHECK(outcome IN ('completed','failed')),
    detail TEXT NOT NULL,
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
