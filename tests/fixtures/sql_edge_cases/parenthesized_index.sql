-- Parentheses alone do not turn a column into an expression index.
CREATE TABLE member (
    id INTEGER PRIMARY KEY,
    email TEXT,
    first_name TEXT,
    last_name TEXT,
    referral TEXT,
    nickname TEXT
);
CREATE UNIQUE INDEX ux_email ON member (((email)) DESC);
CREATE UNIQUE INDEX ux_name ON member ((first_name), (last_name));
CREATE UNIQUE INDEX ux_referral ON member ((referral)) WHERE referral IS NOT NULL;
CREATE UNIQUE INDEX ux_nickname ON member ((lower(nickname)));
