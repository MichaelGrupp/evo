import logging
import sys
from pathlib import Path

# https://docs.python.org/3/howto/logging.html#library-config
from logging import NullHandler

if sys.version_info < (3, 11):  # noqa: UP036 - runtime version guard
    raise Exception("evo requires Python 3.11 or higher.")

logging.getLogger(__name__).addHandler(NullHandler())

PACKAGE_BASE_PATH = Path(__file__).absolute().parent

__version__ = "v1.38.3"


class EvoException(Exception):
    pass
