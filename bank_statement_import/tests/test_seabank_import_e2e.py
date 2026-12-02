# -*- coding: utf-8 -*-
"""End-to-end: run the wizard on a generated PDF and import twice (dedup)."""
import base64
import io

from odoo.tests.common import TransactionCase, tagged


def _make_pdf_bytes():
    """Build a PDF with the real SeaBank layout (desc above, type below date)."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    W, H = A4
    y = H - 40

    def put(x, yy, text, bold=False, size=9):
        c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        c.drawString(x, yy, text)

    # --- page 1 ---
    put(460, y, "REKENING KORAN", bold=True, size=12)
    put(413, y - 14, "S/N S01-260131ZYSKWBID")
    put(492, y - 28, "01 FEB 2026")
    put(40, y - 80, "NO. REKENING SEABANK: 9012-3456-78")
    put(221, y - 100, "01 DEC 2025 sampai 31 DEC 2025")
    put(48, y - 130, "TABUNGAN 965.313 30.000 30.001 965.314")

    hdr = y - 160
    put(48, hdr, "TANGGAL", bold=True)
    put(148, hdr, "TRANSAKSI", bold=True)
    put(296, hdr, "KELUAR (IDR)", bold=True)
    put(401, hdr, "MASUK (IDR)", bold=True)
    put(477, hdr, "SALDO AKHIR (IDR)", bold=True)

    yy = hdr - 26
    # tx1: credit 30.000 -> 995.313 (name above the date row; counterpart bank
    # and the operation type below it, exactly like the real statement)
    put(148, yy, "RIDWAN ADEN GUSNA")
    put(48, yy - 16, "01 DEC")
    put(405, yy - 16, "30.000")
    put(512, yy - 16, "995.313")
    put(148, yy - 24, "PERMATA 4134622275")
    put(148, yy - 32, "Transfer")
    yy -= 68
    # tx2: debit 15.000 -> 980.313
    put(148, yy, "ShopeePay")
    put(48, yy - 16, "05 DEC")
    put(315, yy - 16, "15.000")
    put(512, yy - 16, "980.313")
    put(148, yy - 24, "Pembayaran")
    yy -= 60
    # tx3: debit 15.000 -> 965.313
    put(148, yy, "ShopeePay")
    put(48, yy - 16, "05 DEC")
    put(315, yy - 16, "15.000")
    put(512, yy - 16, "965.313")
    put(148, yy - 24, "Pembayaran")
    yy -= 60
    # tx4: credit 1 -> 965.314
    put(148, yy, "Bunga Tabungan")
    put(48, yy - 16, "10 DEC")
    put(438, yy - 16, "1")
    put(512, yy - 16, "965.314")
    put(148, yy - 24, "Bunga")
    put(480, 40, "halaman 1 dr 1")
    put(40, 24, "Ketentuan Umum")
    c.save()
    return buf.getvalue()


@tagged('post_install', '-at_install')
class TestSeaBankImportE2E(TransactionCase):

    def setUp(self):
        super().setUp()
        self.journal = self.env['account.journal'].search(
            [('type', '=', 'bank')], limit=1)
        if not self.journal:
            self.journal = self.env['account.journal'].create({
                'name': 'Bank Test', 'type': 'bank', 'code': 'BNKT',
            })
        self.journal.bank_statement_parser = 'seabank'

    def _import(self):
        pdf = _make_pdf_bytes()
        wiz = self.env['bank.statement.import.wizard'].create({
            'journal_id': self.journal.id,
            'parser': 'seabank',
            'statement_file': base64.b64encode(pdf).decode(),
            'statement_filename': 'seabank_test.pdf',
        })
        wiz.import_statement()
        return self.env['account.bank.statement'].search(
            [('journal_id', '=', self.journal.id)], order='id desc', limit=1)

    def test_import_creates_statement_with_lines(self):
        statement = self._import()
        self.assertTrue(statement)
        self.assertEqual(len(statement.line_ids), 4)
        self.assertEqual(statement.balance_start, 965313.0)
        self.assertEqual(statement.balance_end_real, 965314.0)
        amounts = sorted(statement.line_ids.mapped('amount'))
        self.assertEqual(amounts, [-15000.0, -15000.0, 1.0, 30000.0])

    def test_reimport_does_not_duplicate(self):
        self._import()
        count_after_first = self.env['account.bank.statement.line'].search_count(
            [('journal_id', '=', self.journal.id)])
        pdf = _make_pdf_bytes()
        wiz = self.env['bank.statement.import.wizard'].create({
            'journal_id': self.journal.id,
            'parser': 'seabank',
            'statement_file': base64.b64encode(pdf).decode(),
            'statement_filename': 'seabank_test.pdf',
        })
        with self.assertRaises(Exception):
            wiz.import_statement()
        count_after_second = self.env['account.bank.statement.line'].search_count(
            [('journal_id', '=', self.journal.id)])
        self.assertEqual(count_after_first, count_after_second)
