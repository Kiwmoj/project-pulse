"""PULSE account server.

The desktop application stores everything locally. This server exists only so
a student can sign in on a second computer and find their records there, and
so the people running PULSE learn when it breaks.

It is deliberately small. It holds accounts, it holds a copy of the records a
signed-in student chose to sync, and it holds usage reports. It does not hold
anything the desktop application cannot rebuild, and losing the whole server
must never cost a student their work: the local SQLite file remains the
original, and the server is the copy.
"""

__version__ = "1.0.0"
