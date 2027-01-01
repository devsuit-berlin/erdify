-- PostgreSQL allows an enum with no labels. A column can still refer to it.
CREATE TYPE mood AS ENUM ();
CREATE TABLE entry (id INTEGER PRIMARY KEY, state mood);
