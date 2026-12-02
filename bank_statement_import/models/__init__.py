from . import parsers


def _get_parsers():
    return parsers._PARSERS


# Since _get_parsers is used by these modules at import time, it must be
# defined above their import.
from . import account_journal  # noqa: E402
from . import account_bank_statement  # noqa: E402
from . import bank_statement_import_wizard  # noqa: E402