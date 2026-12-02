import abc

from odoo import _, fields


class BankStatementParser(abc.ABC):
    """Base class for bank statement parsers.

    Subclasses must define:
      bank_code:  unique technical code of the bank (e.g. 'seabank')
      bank_name:  human readable name of the bank (e.g. 'SeaBank')

    And implement:
      parse(attachment, **kwargs) -> parsed data dict
    """

    bank_code = ''
    bank_name = ''
    file_types = ()  # e.g. ('pdf', 'xlsx')

    @abc.abstractmethod
    def parse(self, attachment, **kwargs):
        """Parse the given ir.attachment and return a dict with keys:

            name:           statement reference (str)
            date:           statement date (date) or None
            balance_start:  opening balance (float) or None
            balance_end:    closing balance (float) or None
            account_number: bank account number (str) or None
            lines:          list of dicts:
                                date:          date
                                payment_ref:   str
                                partner_name:  str or None
                                amount:        float (signed; + credit / - debit)
                                running_balance: float or None
                                transaction_type: str or None
                                unique_import_id: str (dedup key) or None
        """

    # ------------------------------------------------------------------
    # Helpers shared by parsers
    # ------------------------------------------------------------------
    @staticmethod
    def _to_float(value):
        """Parse an ID/IDR number string like '1.234.567,89' or 'Rp 1.234'.

        Handles both thousand separators regardless of locale by removing
        the locale *thousand* separators first, then replacing the decimal
        separator with '.'.
        """
        if value is None:
            return 0.0
        if isinstance(value, (int, float)):
            return float(value)
        text = str(value).strip()
        # Drop currency symbols and spaces ('Rp.' before 'Rp', 'IDR' before 'Rp').
        for token in ('Rp.', 'IDR', 'Rp', 'rp', ' '):
            text = text.replace(token, '')
        text = text.replace('(', '-').replace(')', '').replace('+', '')
        text = text.lstrip('.').rstrip('.')
        if not text:
            return 0.0
        # Negative trailing sign: '123.45-'
        if text.endswith('-'):
            text = '-' + text[:-1]
        # Handle both separator styles deterministically.
        if ',' in text and '.' in text:
            # The LAST occurring separator is the decimal one; the other is thousands.
            if text.rfind(',') > text.rfind('.'):
                text = text.replace('.', '').replace(',', '.')
            else:
                text = text.replace(',', '')
        elif ',' in text:
            # Only commas: either '1,234' (thousands, en-US) or '1234,56' (decimal, id-ID).
            parts = text.split(',')
            if len(parts) == 2 and len(parts[1]) in (1, 2):
                text = text.replace(',', '.')  # decimal comma
            else:
                text = text.replace(',', '')   # thousand comma
        elif '.' in text:
            # Only dots: either '1.234' (thousands, id-ID) or '1234.56' (decimal, en-US).
            parts = text.split('.')
            if len(parts) == 2 and len(parts[1]) in (1, 2):
                pass  # decimal point, keep as-is
            else:
                text = text.replace('.', '')   # thousand dots
        try:
            return float(text)
        except ValueError:
            return 0.0

    @staticmethod
    def _to_date(value, fmt='%d/%m/%Y'):
        if not value:
            return None
        if isinstance(value, fields.Date):
            return value
        if isinstance(value, __import__('datetime').date):
            return value
        text = str(value).strip()
        for pattern in (fmt, '%Y-%m-%d', '%d-%m-%Y', '%m/%d/%Y'):
            try:
                return __import__('datetime').datetime.strptime(text, pattern).date()
            except ValueError:
                continue
        return None