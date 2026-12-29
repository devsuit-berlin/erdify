-- PostgreSQL DDL (parsed with --sql-dialect postgres): a column typed with a
-- quoted enum name, which is read without its quotes, like the CREATE TYPE.
CREATE TYPE "order state" AS ENUM ('new', 'done');
CREATE TABLE "order" (id INTEGER PRIMARY KEY, state "order state" NOT NULL);

-- The dot is part of the quoted name, not a schema separator (#336).
CREATE TYPE "billing.state" AS ENUM ('open', 'paid');
CREATE TABLE invoice (id INTEGER PRIMARY KEY, state "billing.state");
