"""Parser registry.

Each parser is a subclass of BankStatementParser registered by its
`bank_code` attribute. Parsers are looked up through the registry so that
adding a new bank only requires writing a parser and dropping it into
this package.
"""

_PARSERS = {}


def register(parser_cls):
    code = getattr(parser_cls, 'bank_code', None)
    if not code:
        raise ValueError("Parser %s must define bank_code" % parser_cls)
    _PARSERS[code] = parser_cls
    return parser_cls


from . import base  # noqa: E402
from . import seabank  # noqa: E402