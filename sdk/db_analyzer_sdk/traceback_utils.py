"""Traceback inspection utility to locate application caller frames."""

import os
import traceback

# Frame substrings to skip when resolving original application caller location
FRAME_EXCLUDE_PATHS = (
    f"{os.path.sep}db_analyzer_sdk{os.path.sep}",
    f"{os.path.sep}sqlalchemy{os.path.sep}",
    f"{os.path.sep}asyncpg{os.path.sep}",
    f"{os.path.sep}starlette{os.path.sep}",
    f"{os.path.sep}fastapi{os.path.sep}",
    f"{os.path.sep}uvicorn{os.path.sep}",
    "threading.py",
    "asyncio",
    f"{os.path.sep}site-packages{os.path.sep}",
    "<frozen ",
)


def get_application_caller() -> tuple[str | None, int | None]:
    """Inspect current call stack and return (file_path, line_number) of application code.

    Skips internal SDK frames, ORM layers, and async runtime dispatchers.
    """
    try:
        stack = traceback.extract_stack()
        # Walk stack backwards from current frame
        for frame in reversed(stack[:-1]):
            filename = frame.filename
            if any(exclude in filename for exclude in FRAME_EXCLUDE_PATHS):
                continue
            return filename, frame.lineno

        # Fallback to the immediate caller if no application frame was filtered
        if len(stack) > 1:
            return stack[-2].filename, stack[-2].lineno
        return None, None
    except Exception:
        return None, None
