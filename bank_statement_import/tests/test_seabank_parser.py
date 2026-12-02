# -*- coding: utf-8 -*-
"""Pure parser tests for the SeaBank statement parser.

No real PDF is committed: the fixtures reproduce the *real* layout, verified
against an actual statement, where the description sits ABOVE its date row and
the operation type sits BELOW it:

    RIDWAN ADEN NANDA GUSNA
    01 DEC 30.000 995.313
    PERMATA 4134622275
    Transfer
"""
from datetime import date

from odoo.tests.common import TransactionCase, tagged

from odoo.addons.bank_statement_import.models.parsers.seabank import SeaBankParser


def w(text, x0, top):
    return {'text': text, 'x0': x0, 'x1': x0 + 6 * len(text), 'top': top,
            'bottom': top + 8}


def page(items):
    """Build one page from (text, x0, top) triples."""
    return [w(t, x, top) for (t, x, top) in items]


# Column x positions taken from the real document (page width 595 pt).
X_TGL, X_DESC = 48, 148
X_KELUAR, X_MASUK, X_SALDO = 296, 401, 477
X_NUM_KELUAR, X_NUM_MASUK, X_NUM_SALDO = 315, 405, 512


def header_row(top):
    return [
        ('TANGGAL', X_TGL, top), ('TRANSAKSI', X_DESC, top),
        ('KELUAR', X_KELUAR, top), ('(IDR)', X_KELUAR + 31, top),
        ('MASUK', X_MASUK, top), ('(IDR)', X_MASUK + 29, top),
        ('SALDO', X_SALDO, top), ('AKHIR', X_SALDO + 27, top),
        ('(IDR)', X_SALDO + 52, top),
    ]


@tagged('post_install', '-at_install')
class TestSeaBankParser(TransactionCase):
    """Pure parser tests: no real PDF is committed."""

    def setUp(self):
        super().setUp()
        self.parser = SeaBankParser()

    def _fixture_pages(self):
        p1 = [
            ('REKENING', 460, 32), ('KORAN', 520, 32),
            ('S/N', 413, 46), ('S01-260131ZYSKWBID', 437, 46),
            ('01', 492, 60), ('FEB', 508, 60), ('2026', 532, 60),
            ('NO.', 40, 130), ('REKENING', 59, 130), ('SEABANK:', 109, 130),
            ('9012-3456-78', 158, 130),
            ('01', 221, 260), ('DEC', 235, 260), ('2025', 256, 260),
            ('sampai', 281, 260), ('31', 316, 260), ('DEC', 330, 260),
            ('2025', 352, 260),
            ('TABUNGAN', 48, 322), ('965.313', 208, 322), ('30.000', 303, 322),
            ('30.001', 405, 322), ('965.314', 517, 322),
        ]
        p1 += header_row(434)
        # transaction 1: credit 30.000, saldo 995.313
        p1 += [('RIDWAN', X_DESC, 460), ('ADEN', 180, 460), ('GUSNA', 214, 460)]
        p1 += [('01', X_TGL, 466), ('DEC', 61, 466),
               ('30.000', X_NUM_MASUK, 466), ('995.313', X_NUM_SALDO, 466)]
        p1 += [('PERMATA', X_DESC, 474), ('4134622275', 200, 474)]
        p1 += [('Transfer', X_DESC, 482)]
        # transaction 2: debit 15.000, saldo 980.313
        p1 += [('ShopeePay', X_DESC, 500)]
        p1 += [('05', X_TGL, 506), ('DEC', 61, 506),
               ('15.000', X_NUM_KELUAR, 506), ('980.313', X_NUM_SALDO, 506)]
        p1 += [('Pembayaran', X_DESC, 514)]

        p2 = [
            ('REKENING', 460, 32), ('KORAN', 520, 32),
            ('S/N', 413, 46), ('S01-260131ZYSKWBID', 437, 46),
            # date-only row that repeats on every page: must be ignored
            ('01', 492, 60), ('FEB', 508, 60), ('2026', 532, 60),
        ]
        p2 += header_row(110)
        # transaction 3: debit 15.000, saldo 965.313
        p2 += [('ShopeePay', X_DESC, 136)]
        p2 += [('05', X_TGL, 142), ('DEC', 61, 142),
               ('15.000', X_NUM_KELUAR, 142), ('965.313', X_NUM_SALDO, 142)]
        p2 += [('Pembayaran', X_DESC, 150)]
        # transaction 4: credit 1, saldo 965.314
        p2 += [('Bunga', X_DESC, 168), ('Tabungan', 176, 168)]
        p2 += [('10', X_TGL, 174), ('DEC', 61, 174),
               ('1', X_NUM_MASUK + 30, 174), ('965.314', X_NUM_SALDO, 174)]
        p2 += [('Bunga', X_DESC, 182)]
        # footer "dr" (not "dari") + stop marker
        p2 += [('halaman', 480, 790), ('2', 529, 790), ('dr', 539, 790),
               ('2', 553, 790)]
        p2 += [('Ketentuan', 40, 810), ('Umum', 90, 810)]
        return [page(p1), page(p2)]

    def test_parse_basic(self):
        data = self.parser._parse_pages_words(self._fixture_pages())
        self.assertEqual(data['account_number'], '9012345678')
        self.assertEqual(data['date'], date(2025, 12, 31))
        self.assertEqual(data['balance_start'], 965313.0)
        self.assertEqual(data['balance_end'], 965314.0)
        self.assertEqual(len(data['lines']), 4)

    def test_amounts_and_running_balance(self):
        data = self.parser._parse_pages_words(self._fixture_pages())
        self.assertEqual(
            [l['amount'] for l in data['lines']],
            [30000.0, -15000.0, -15000.0, 1.0])
        self.assertEqual(
            [l['running_balance'] for l in data['lines']],
            [995313.0, 980313.0, 965313.0, 965314.0])

    def test_description_comes_from_the_block_around_the_date(self):
        data = self.parser._parse_pages_words(self._fixture_pages())
        refs = [l['payment_ref'] for l in data['lines']]
        self.assertEqual(refs[0], 'RIDWAN ADEN GUSNA PERMATA 4134622275 transfer')
        self.assertEqual(refs[1], 'ShopeePay pembayaran')
        self.assertEqual(refs[3], 'Bunga Tabungan bunga')

    def test_page_header_date_and_footer_are_not_transactions(self):
        data = self.parser._parse_pages_words(self._fixture_pages())
        for line in data['lines']:
            self.assertNotIn('halaman', line['payment_ref'])
            self.assertNotIn('FEB', line['payment_ref'])
        # every transaction must belong to the statement period
        self.assertTrue(all(l['date'].month == 12 for l in data['lines']))

    def test_unique_import_ids_are_distinct_for_identical_tx(self):
        data = self.parser._parse_pages_words(self._fixture_pages())
        ids = [l['unique_import_id'] for l in data['lines']]
        self.assertEqual(len(ids), len(set(ids)))

    def test_running_balance_mismatch_raises(self):
        pages = self._fixture_pages()
        # Corrupt one saldo value so the arithmetic no longer adds up.
        for word in pages[0]:
            if word['text'] == '980.313':
                word['text'] = '999.999'
        with self.assertRaises(Exception):
            self.parser._parse_pages_words(pages)
