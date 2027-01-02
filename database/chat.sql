CREATE TABLE IF NOT EXISTS order_chat_messages (
    id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    thread_key TEXT NOT NULL,
    sender_id INTEGER NOT NULL REFERENCES users(id),
    request_id TEXT NOT NULL,
    body TEXT NOT NULL CHECK(length(body) BETWEEN 1 AND 1000),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    UNIQUE(order_id, thread_key, sender_id, request_id)
);
CREATE INDEX IF NOT EXISTS chat_messages_by_thread
    ON order_chat_messages(order_id, thread_key, id);

CREATE TABLE IF NOT EXISTS order_chat_reads (
    order_id INTEGER NOT NULL REFERENCES orders(id),
    thread_key TEXT NOT NULL,
    user_id INTEGER NOT NULL REFERENCES users(id),
    last_read_id INTEGER NOT NULL REFERENCES order_chat_messages(id),
    PRIMARY KEY(order_id, thread_key, user_id)
);

CREATE TABLE IF NOT EXISTS support_messages (
    id INTEGER PRIMARY KEY,
    account_id INTEGER NOT NULL REFERENCES users(id),
    sender_id INTEGER NOT NULL REFERENCES users(id),
    request_id TEXT NOT NULL,
    body TEXT NOT NULL CHECK(length(body) BETWEEN 1 AND 1000),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    UNIQUE(account_id, sender_id, request_id)
);
CREATE INDEX IF NOT EXISTS support_messages_by_account ON support_messages(account_id,id);

CREATE TABLE IF NOT EXISTS support_reads (
    account_id INTEGER NOT NULL REFERENCES users(id),
    user_id INTEGER NOT NULL REFERENCES users(id),
    last_read_id INTEGER NOT NULL REFERENCES support_messages(id),
    PRIMARY KEY(account_id, user_id)
);

CREATE TABLE IF NOT EXISTS order_chat_images (
    message_id INTEGER PRIMARY KEY REFERENCES order_chat_messages(id) ON DELETE CASCADE,
    width INTEGER NOT NULL CHECK(width BETWEEN 1 AND 1600),
    height INTEGER NOT NULL CHECK(height BETWEEN 1 AND 1600),
    content BLOB NOT NULL CHECK(length(content) BETWEEN 1 AND 2097152)
);

CREATE TABLE IF NOT EXISTS support_chat_images (
    message_id INTEGER PRIMARY KEY REFERENCES support_messages(id) ON DELETE CASCADE,
    width INTEGER NOT NULL CHECK(width BETWEEN 1 AND 1600),
    height INTEGER NOT NULL CHECK(height BETWEEN 1 AND 1600),
    content BLOB NOT NULL CHECK(length(content) BETWEEN 1 AND 2097152)
);
