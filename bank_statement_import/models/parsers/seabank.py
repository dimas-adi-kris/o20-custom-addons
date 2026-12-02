import io
import re
from datetime import date as date_cls

import pdfplumber

from odoo.exceptions import UserError

from . import register
from .base import BankStatementParser


@register
class SeaBankParser(BankStatementParser):
    """Parser for SeaBank (Indonesia) e-statement PDFs.

    Layout, verified against a real statement (6 pages, Jan 2026):

        REKENING KORAN
        S/N S01-260131ZYSKWBID
        01 FEB 2026                                  <- issue date, NOT a row
        DIMAS ADITYA KRISTIANTO
        NO. REKENING SEABANK: 901977274616
        RINGKASAN REKENING
        01 JAN 2026 sampai 31 JAN 2026               <- period
        REKENING SALDO AWAL (IDR) TRANSAKSI KELUAR (IDR) ...
        TABUNGAN 196.061 1.106.388 1.000.304 89.977   <- summary
        TOTAL: 89.977
        TABUNGAN - RINCIAN TRANSAKSI
        TANGGAL TRANSAKSI KELUAR (IDR) MASUK (IDR) SALDO AKHIR (IDR)   <- table header
        Bunga Tabungan
        01 JAN 13 196.074                            <- date row
        Bunga
        ...
        Ketentuan Umum                               <- stop here

    Key geometry facts (x coordinates in points, page width 595):

      * The transaction description sits **above** its date row, and the
        operation type (Bunga / Transfer / Pembayaran) sits **below** it:

            DIMAS ADITYA
            KRISTIANTO
            09 JAN 200.000 202.388
            UOB 7513488460
            Transfer

        So the text lines between two date rows are "[type of the previous
        transaction] + [name of the next one]".

      * Description words live in the left band (x < ~286); the three money
        columns start at x > ~300 and are told apart by their x centre, never
        by token order, because only one of KELUAR/MASUK is filled per row.

      * A description fragment can also share the date row itself:

            NASI GORENG PAK
            17 JAN KUMIS QR 18.000 92.133
            Pembayaran

    The signed amount is taken as masuk - keluar and every row is checked
    against its own running balance (the statement's arithmetic is the ground
    truth); any mismatch aborts the import with a UserError.
    """

    bank_code = 'seabank'
    bank_name = 'SeaBank'
    file_types = ('pdf',)

    MONTHS = {
        'JAN': 1, 'FEB': 2, 'MAR': 3, 'APR': 4, 'MAY': 5, 'JUN': 6,
        'JUL': 7, 'AUG': 8, 'SEP': 9, 'OCT': 10, 'NOV': 11, 'DEC': 12,
    }
    # Operation types that always terminate a transaction's trailing block.
    TYPES = ('bunga', 'transfer', 'pembayaran')

    _NUM_RE = re.compile(r'^-?[0-9][0-9.,]*$')
    _DAY_RE = re.compile(r'^\d{1,2}$')
    _MONTH_RE = re.compile(r'^[A-Za-z]{3}$')
    # \s would swallow the newline and run into the next row's date, so the
    # account body is restricted to digits, spaces and hyphens explicitly.
    _ACCOUNT_RE = re.compile(
        r'NO\.?\s*REKENING\s*(?:SEABANK)?\s*[:.]?\s*([0-9][0-9 \-]{5,})', re.I)
    _PERIOD_RE = re.compile(
        r'(\d{1,2}\s+[A-Za-z]{3}\s+\d{4})\s*'
        r'(?:sampai|s/d|s\.d\.|sampai\s+dengan|[-–—])\s*'
        r'(\d{1,2}\s+[A-Za-z]{3}\s+\d{4})',
        re.I)
    _SUMMARY_RE = re.compile(
        r'TABUNGAN\s+([0-9.,]+)\s+([0-9.,]+)\s+([0-9.,]+)\s+([0-9.,]+)', re.I)
    _STOP_RE = re.compile(r'ketentuan\s+umum', re.I)
    _NOISE_RE = re.compile(
        r'^(rekening\s+koran|halaman\s+\d+\s+(?:dr|dari)\s+\d+|s/n\b)', re.I)
    _ISSUE_DATE_RE = re.compile(
        r'^\d{1,2}\s+[A-Za-z]{3}\s+\d{4}$')
    _SALDO_AWAL_RE = re.compile(r'^saldo\s+awal', re.I)
    _SALDO_AKHIR_RE = re.compile(r'^saldo\s+akhir', re.I)

    ROW_TOLERANCE = 3.0   # points; words within this vertical gap share a row
    LEFT_MARGIN = 10.0    # description band ends this far left of the first column

    # ------------------------------------------------------------------
    # Entry point
    # ------------------------------------------------------------------
    def parse(self, attachment, **kwargs):
        raw = attachment.raw
        if hasattr(raw, 'content'):
            raw = raw.content
        if not raw:
            raise ValueError("Attachment is empty")

        pdf = pdfplumber.open(io.BytesIO(raw))
        try:
            pages_words = []
            for page in pdf.pages:
                try:
                    words = page.extract_words(
                        use_text_flow=False, keep_blank_chars=False)
                except Exception:
                    words = []
                pages_words.append(words or [])
        finally:
            pdf.close()

        return self._parse_pages_words(
            pages_words, statement_name=kwargs.get('statement_name'))

    # ------------------------------------------------------------------
    # Core (pure) logic - testable without a real PDF
    # ------------------------------------------------------------------
    def _parse_pages_words(self, pages_words, statement_name=None):
        all_rows = []
        for words in pages_words:
            all_rows.extend(self._words_to_rows(words))

        text_blob = '\n'.join(
            ' '.join(w['text'] for w in row['words']) for row in all_rows)

        account = self._extract_account(text_blob)
        period = self._extract_period(text_blob)
        summary = self._extract_summary(text_blob)
        year = period[1].year if period else None

        transactions = self._collect_transactions(all_rows)

        balance_start = summary.get('awal')
        balance_end = summary.get('akhir')
        lines = []
        problems = []
        seq = 0
        running = balance_start

        for tx in transactions:
            name = re.sub(r'\s+', ' ', ' '.join(tx['name'])).strip()
            extra = re.sub(r'\s+', ' ', ' '.join(tx['extra'])).strip()
            type_ = tx.get('type')
            desc = ' '.join(p for p in (name, extra, type_) if p).strip()
            date_val = self._tx_date(tx, year)

            if self._SALDO_AWAL_RE.match(desc):
                if balance_start is None and tx.get('saldo') is not None:
                    balance_start = tx['saldo']
                    running = balance_start
                continue
            if self._SALDO_AKHIR_RE.match(desc):
                if balance_end is None and tx.get('saldo') is not None:
                    balance_end = tx['saldo']
                continue

            if tx.get('saldo') is None and tx.get('keluar') is None and tx.get('masuk') is None:
                continue

            masuk = tx.get('masuk') or 0.0
            keluar = tx.get('keluar') or 0.0
            amount = masuk - keluar
            saldo = tx.get('saldo')

            if saldo is not None and running is not None:
                if abs((running + amount) - saldo) > 0.5:
                    problems.append(
                        '%s %s: expected balance %s but the statement shows %s'
                        % (date_val, desc[:40], running + amount, saldo))
            if saldo is not None:
                running = saldo
            elif running is not None:
                running += amount

            seq += 1
            # NOTE: never name this local 'uid'. Odoo's translation machinery
            # (_get_uid) scans frame locals for a variable called 'uid' and would
            # browse res.users with this string's characters as ids.
            import_id = 'seabank-%s-%s-%s-%s-%s' % (
                account or '', date_val.strftime('%Y%m%d'), seq, amount, saldo)
            lines.append({
                'date': date_val,
                'payment_ref': desc or '/',
                'partner_name': name or None,
                'amount': amount,
                'running_balance': saldo,
                'transaction_type': type_,
                'unique_import_id': import_id,
                'seq': seq,
            })

        if not lines:
            raise UserError(
                "No transactions were found in this SeaBank statement. "
                "The PDF layout may not match the expected format."
            )

        self._validate_totals(summary, lines, problems)

        period_str = ''
        if period:
            period_str = '%s - %s' % (period[0], period[1])

        return {
            'name': statement_name or 'SeaBank %s' % (period_str or account or ''),
            'date': period[1] if period else None,
            'balance_start': balance_start,
            'balance_end': balance_end,
            'account_number': account,
            'lines': lines,
        }

    # ------------------------------------------------------------------
    # Layout helpers
    # ------------------------------------------------------------------
    def _words_to_rows(self, words):
        rows = []
        for w in sorted(words, key=lambda x: (x['top'], x['x0'])):
            if rows and abs(rows[-1]['top'] - w['top']) <= self.ROW_TOLERANCE:
                rows[-1]['words'].append(w)
            else:
                rows.append({'top': w['top'], 'words': [w]})
        for row in rows:
            row['words'].sort(key=lambda x: x['x0'])
        return rows

    def _is_table_header(self, row):
        text = {w['text'].upper() for w in row['words']}
        return 'TANGGAL' in text and 'TRANSAKSI' in text

    def _column_anchors(self, row):
        """Return the x-centre of each money column and the description bound.

        Column header groups span from the keyword up to (but not including)
        the next keyword, so "KELUAR (IDR)" is one group.
        """
        groups = {}
        current = None
        for w in row['words']:
            up = w['text'].upper()
            if up.startswith('KELUAR'):
                current = 'keluar'
                groups[current] = [w]
            elif up.startswith('MASUK'):
                current = 'masuk'
                groups[current] = [w]
            elif up.startswith('SALDO'):
                current = 'saldo'
                groups[current] = [w]
            elif current is not None:
                groups[current].append(w)
        if not all(k in groups for k in ('keluar', 'masuk', 'saldo')):
            return None
        anchors = {}
        for key, group in groups.items():
            x0 = min(w['x0'] for w in group)
            x1 = max(w['x1'] for w in group)
            anchors[key] = (x0 + x1) / 2.0
            anchors[key + '_x0'] = x0
        anchors['left_bound'] = min(
            anchors['keluar_x0'], anchors['masuk_x0'], anchors['saldo_x0']
        ) - self.LEFT_MARGIN
        return anchors

    def _nearest_col(self, word, anchors):
        center = (word['x0'] + word['x1']) / 2.0
        best = None
        best_dist = None
        for col in ('keluar', 'masuk', 'saldo'):
            dist = abs(center - anchors[col])
            if best_dist is None or dist < best_dist:
                best, best_dist = col, dist
        return best

    def _row_date(self, row):
        words = row['words']
        if len(words) < 2:
            return None
        day_w, mon_w = words[0]['text'], words[1]['text']
        if not self._DAY_RE.match(day_w) or not self._MONTH_RE.match(mon_w):
            return None
        month = self.MONTHS.get(mon_w.upper())
        if not month:
            return None
        return int(day_w), month

    def _strip_date_tokens(self, tokens):
        if len(tokens) >= 2 and self._DAY_RE.match(tokens[0]) \
                and self._MONTH_RE.match(tokens[1]):
            return tokens[2:]
        return tokens

    # ------------------------------------------------------------------
    # Transaction collection
    # ------------------------------------------------------------------
    def _collect_transactions(self, all_rows):
        txns = []
        anchors = None
        acc = []  # text lines seen since the last date row

        for row in all_rows:
            text = ' '.join(w['text'] for w in row['words']).strip()
            if not text:
                continue
            if self._STOP_RE.search(text):
                break
            if self._is_table_header(row):
                # Page break: the pending block still belongs to the previous
                # page's last transaction, then the page header junk is dropped.
                if anchors is not None and acc:
                    self._attach_trailing(txns, acc)
                acc = []
                anchors = self._column_anchors(row) or anchors
                continue
            if anchors is None:
                continue
            if self._NOISE_RE.search(text):
                continue
            if self._ISSUE_DATE_RE.match(text):
                # "01 FEB 2026" - the statement issue date repeated on every
                # page, not a transaction row.
                continue

            left = anchors['left_bound']
            desc_tokens = []
            nums = []
            for w in row['words']:
                token = w['text']
                if w['x0'] >= left and self._NUM_RE.match(token):
                    nums.append((self._nearest_col(w, anchors), token))
                elif w['x0'] < left:
                    desc_tokens.append(token)

            row_date = self._row_date(row)
            if row_date and nums:
                desc_tokens = self._strip_date_tokens(desc_tokens)
                if txns:
                    trailing, this_name = self._split_block(acc)
                    if trailing:
                        self._attach_trailing(txns, trailing)
                else:
                    this_name = list(acc)
                txns.append({
                    'date': row_date,
                    'name': this_name + desc_tokens,
                    'extra': [],
                    'type': None,
                    'nums': nums,
                })
                acc = []
            elif row_date:
                # A date without any money column (e.g. the issue date
                # "01 FEB 2026" at the top of every page): ignore it.
                continue
            else:
                acc.append(text)

        if txns and acc:
            self._attach_trailing(txns, acc)

        # Resolve numbers into keluar/masuk/saldo per transaction.
        for tx in txns:
            tx['keluar'] = tx['masuk'] = tx['saldo'] = None
            for col, token in tx['nums']:
                value = self._to_float(token)
                if col == 'keluar' and tx['keluar'] is None:
                    tx['keluar'] = value
                elif col == 'masuk' and tx['masuk'] is None:
                    tx['masuk'] = value
                elif col == 'saldo' and tx['saldo'] is None:
                    tx['saldo'] = value
        return txns

    def _split_block(self, block):
        """Split a between-dates text block into (trailing, next_name).

        The block is [type of the previous transaction] + [name of the next
        one]; the last operation-type keyword marks the boundary. When no
        keyword is present the whole block is the next name.
        """
        last = None
        for i, line in enumerate(block):
            if line.strip().lower() in self.TYPES:
                last = i
        if last is None:
            return [], list(block)
        return list(block[:last + 1]), list(block[last + 1:])

    def _attach_trailing(self, txns, block):
        """Attach a trailing text block (counterpart bank, then type) to the
        most recently collected transaction."""
        if not txns or not block:
            return
        lines = list(block)
        if lines[-1].strip().lower() in self.TYPES:
            txns[-1]['type'] = lines[-1].strip().lower()
            lines = lines[:-1]
        txns[-1]['extra'].extend(lines)

    def _tx_date(self, tx, year):
        day, month = tx['date']
        if year:
            try:
                return date_cls(year, month, day)
            except ValueError:
                pass
        return date_cls(2000, month, day)

    # ------------------------------------------------------------------
    # Header parsing
    # ------------------------------------------------------------------
    def _extract_account(self, text):
        m = self._ACCOUNT_RE.search(text)
        if not m:
            return None
        return re.sub(r'[\s\-]', '', m.group(1))

    def _to_date_any(self, value):
        for fmt in ('%d %b %Y', '%d %B %Y'):
            try:
                return date_cls.fromisoformat(
                    __import__('datetime').datetime.strptime(value, fmt).date().isoformat())
            except ValueError:
                continue
        return None

    def _extract_period(self, text):
        m = self._PERIOD_RE.search(text)
        if not m:
            return None
        start = self._to_date_any(m.group(1))
        end = self._to_date_any(m.group(2))
        if not start or not end:
            return None
        return start, end

    def _extract_summary(self, text):
        m = self._SUMMARY_RE.search(text)
        if not m:
            return {}
        return {
            'awal': self._to_float(m.group(1)),
            'keluar_total': self._to_float(m.group(2)),
            'masuk_total': self._to_float(m.group(3)),
            'akhir': self._to_float(m.group(4)),
        }

    # ------------------------------------------------------------------
    # Validation
    # ------------------------------------------------------------------
    def _validate_totals(self, summary, lines, problems):
        if summary:
            total_masuk = sum(l['amount'] for l in lines if l['amount'] > 0)
            total_keluar = sum(-l['amount'] for l in lines if l['amount'] < 0)
            if summary.get('masuk_total') is not None and abs(total_masuk - summary['masuk_total']) > 1:
                problems.append(
                    'total incoming %s does not match the statement summary %s'
                    % (total_masuk, summary['masuk_total']))
            if summary.get('keluar_total') is not None and abs(total_keluar - summary['keluar_total']) > 1:
                problems.append(
                    'total outgoing %s does not match the statement summary %s'
                    % (total_keluar, summary['keluar_total']))
            if summary.get('awal') is not None and summary.get('akhir') is not None:
                expected_end = summary['awal'] + summary['masuk_total'] - summary['keluar_total']
                if abs(expected_end - summary['akhir']) > 1:
                    problems.append(
                        'opening + in - out (%s) does not match the closing balance %s'
                        % (expected_end, summary['akhir']))
        if problems:
            raise UserError(
                "The SeaBank statement could not be imported because the "
                "running balance does not add up:\n\n- " + "\n- ".join(problems))
