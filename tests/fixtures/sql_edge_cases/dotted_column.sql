-- The dot belongs to the column name in both forms of REFERENCES.
CREATE TABLE parent ("item.id" INTEGER PRIMARY KEY);
CREATE TABLE child (
    first_ref INTEGER REFERENCES parent("item.id"),
    second_ref INTEGER,
    FOREIGN KEY (second_ref) REFERENCES parent("item.id")
);
