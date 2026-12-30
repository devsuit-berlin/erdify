"""Self-referential remote_side names a column by its key (#314)."""

from sqlalchemy import Column, ForeignKey, Integer, Table
from sqlalchemy.orm import registry, relationship

reg = registry()
node = Table(
    "node",
    reg.metadata,
    Column("id", Integer, primary_key=True),
    Column("parent_id", ForeignKey("node.id"), key="parent"),
)


class Node:
    pass


reg.map_imperatively(
    Node,
    node,
    properties={
        "ancestor": relationship(Node, remote_side=[node.c.id]),
        "children": relationship(Node, remote_side=[node.c.parent], viewonly=True),
        "kids": relationship(Node, remote_side="Node.parent", viewonly=True),
    },
)
