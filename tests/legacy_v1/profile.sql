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
