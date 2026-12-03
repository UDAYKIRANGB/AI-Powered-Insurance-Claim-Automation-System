"""Helpers to read stored files from any storage backend (local disk or S3)."""
import os
import tempfile
from contextlib import ExitStack, contextmanager


@contextmanager
def local_path(field_file):
    path = None
    try:
        path = field_file.path                       # local filesystem storage
    except (NotImplementedError, ValueError, AttributeError):
        pass
    if path:
        yield path
        return
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=os.path.splitext(field_file.name)[1])
    try:
        with field_file.open('rb') as src:
            for chunk in src.chunks():
                tmp.write(chunk)
        tmp.close()
        yield tmp.name
    finally:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass


@contextmanager
def local_paths(docs):
    with ExitStack() as stack:
        yield [stack.enter_context(local_path(d.file)) for d in docs]
