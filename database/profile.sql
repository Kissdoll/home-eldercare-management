CREATE TABLE IF NOT EXISTS user_profiles (
    user_id INTEGER PRIMARY KEY REFERENCES users(id),
    phone TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    gender TEXT NOT NULL DEFAULT '',
    age INTEGER CHECK(age BETWEEN 0 AND 150)
);

CREATE TABLE IF NOT EXISTS account_recovery (
    user_id INTEGER PRIMARY KEY REFERENCES users(id),
    code_digest BLOB NOT NULL
);

CREATE TABLE IF NOT EXISTS elder_profiles (
    elder_id INTEGER PRIMARY KEY REFERENCES elders(id),
    full_name TEXT NOT NULL DEFAULT '',
    gender TEXT NOT NULL DEFAULT '',
    age INTEGER CHECK(age BETWEEN 0 AND 150),
    phone TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS elder_profile_details (
    elder_id INTEGER PRIMARY KEY REFERENCES elders(id),
    identity_number TEXT NOT NULL DEFAULT '',
    former_employer TEXT NOT NULL DEFAULT '',
    marital_status TEXT NOT NULL DEFAULT '',
    children_location TEXT NOT NULL DEFAULT '',
    health_status TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS family_identity (
    user_id INTEGER PRIMARY KEY REFERENCES users(id),
    identity_number TEXT NOT NULL DEFAULT '',
    residence TEXT NOT NULL DEFAULT '',
    marital_status TEXT NOT NULL DEFAULT '',
    identity_status TEXT NOT NULL DEFAULT 'incomplete' CHECK(identity_status IN ('incomplete','pending','verified')),
    submitted_at TEXT,
    reviewed_at TEXT,
    reviewed_by INTEGER REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS elder_consent_evidence (
    family_user_id INTEGER NOT NULL,
    elder_id INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('signature','video')),
    mime TEXT NOT NULL CHECK(mime IN ('image/png','video/webm','video/mp4')),
    content BLOB NOT NULL,
    consent_text TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    reviewed_at TEXT,
    reviewed_by INTEGER REFERENCES users(id),
    PRIMARY KEY(family_user_id,elder_id),
    FOREIGN KEY(family_user_id,elder_id) REFERENCES elder_access(user_id,elder_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS elder_identity_photos (
    elder_id INTEGER PRIMARY KEY REFERENCES elders(id),
    content BLOB NOT NULL
);
