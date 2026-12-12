from contextvars import ContextVar

# Only an authorized parent deletion may bypass publication invariants while
# removing its own dependent records. Never accepted from document flags/input.
deleting = ContextVar("ling_resource_deleting", default=False)
