"""A live map of a UniFi network."""

import sys

if sys.version_info < (3, 11):  # noqa: UP036
    sys.exit("netmap needs Python 3.11 or later. This is " + sys.version.split()[0])
