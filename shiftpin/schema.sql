CREATE TABLE IF NOT EXISTS meta (
    id INTEGER PRIMARY KEY CHECK (id=1),
    mode TEXT NOT NULL,
    key_check BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS stores (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL COLLATE NOCASE UNIQUE,
    address TEXT NOT NULL,
    lat REAL NOT NULL CHECK(lat BETWEEN -90 AND 90),
    lon REAL NOT NULL CHECK(lon BETWEEN -180 AND 180),
    radius INTEGER NOT NULL CHECK(radius IN (50,100)),
    revision INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS people (
    id INTEGER PRIMARY KEY,
    login TEXT NOT NULL COLLATE NOCASE UNIQUE,
    name TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('manager','employee')),
    password TEXT NOT NULL,
    temp_until INTEGER,
    store_id INTEGER REFERENCES stores(id),
    enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)),
    face BLOB,
    enrolled_at INTEGER,
    revision INTEGER NOT NULL DEFAULT 1,
    CHECK((role='manager' AND store_id IS NULL) OR (role='employee' AND store_id IS NOT NULL)),
    CHECK((face IS NULL)=(enrolled_at IS NULL))
);
CREATE TABLE IF NOT EXISTS sessions (
    sid TEXT PRIMARY KEY,
    person INTEGER NOT NULL REFERENCES people(id),
    expires INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS session_person ON sessions(person);
CREATE TABLE IF NOT EXISTS device_bindings (
    person INTEGER PRIMARY KEY REFERENCES people(id),
    key_hash TEXT NOT NULL UNIQUE,
    platform TEXT NOT NULL CHECK(platform IN ('android','ios')),
    public_key BLOB NOT NULL,
    counter INTEGER NOT NULL DEFAULT 0,
    enrolled_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS enrollment_grants (
    person INTEGER PRIMARY KEY REFERENCES people(id),
    approver INTEGER NOT NULL REFERENCES people(id),
    digest BLOB NOT NULL,
    revision INTEGER NOT NULL,
    expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS shifts (
    id INTEGER PRIMARY KEY,
    person INTEGER NOT NULL REFERENCES people(id),
    store INTEGER NOT NULL REFERENCES stores(id),
    store_name TEXT NOT NULL,
    started INTEGER NOT NULL,
    in_distance REAL NOT NULL,
    in_accuracy REAL NOT NULL,
    in_radius INTEGER NOT NULL,
    ended INTEGER CHECK(ended IS NULL OR ended >= started),
    out_distance REAL,
    out_accuracy REAL,
    out_radius INTEGER
);
CREATE UNIQUE INDEX IF NOT EXISTS single_open_shift ON shifts(person) WHERE ended IS NULL;
CREATE INDEX IF NOT EXISTS shift_list ON shifts(person,started DESC);
CREATE INDEX IF NOT EXISTS store_list ON shifts(store,started DESC);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY,
    actor INTEGER NOT NULL REFERENCES people(id),
    employee INTEGER REFERENCES people(id),
    store INTEGER REFERENCES stores(id),
    event TEXT NOT NULL,
    created INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS audit_time ON audit(created);
CREATE TABLE IF NOT EXISTS limits (
    bucket TEXT PRIMARY KEY,
    count INTEGER NOT NULL,
    expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS seen_frames (
    person INTEGER NOT NULL REFERENCES people(id),
    fingerprint BLOB NOT NULL,
    expires INTEGER NOT NULL,
    PRIMARY KEY(person,fingerprint)
);
PRAGMA user_version = 1;
