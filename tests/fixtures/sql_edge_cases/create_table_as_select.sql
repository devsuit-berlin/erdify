-- CREATE TABLE ... AS SELECT: the columns come from the SELECT list, with no
-- declared type and no keys.
CREATE TABLE customer (
    id INTEGER PRIMARY KEY,
    email TEXT NOT NULL,
    country TEXT
);

CREATE TABLE customer_copy AS
SELECT c.id, c.email AS contact, upper(c.country) AS country_code FROM customer AS c;

CREATE TABLE contact AS
WITH recent AS (SELECT id, email FROM customer)
SELECT id, email FROM recent
UNION ALL
SELECT id, contact FROM customer_copy;
