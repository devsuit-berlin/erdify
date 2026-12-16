-- Columns declared without a type, which SQLite allows.
CREATE TABLE setting (
    id INTEGER PRIMARY KEY,
    name,
    value NOT NULL UNIQUE
);
