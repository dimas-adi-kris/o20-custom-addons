# -*- coding: utf-8 -*-
from odoo import fields, models

NTFY_PRIORITY_SELECTION = [
    ('1', '1 - Min'),
    ('2', '2 - Low'),
    ('3', '3 - Default'),
    ('4', '4 - High (Heads-up)'),
    ('5', '5 - Urgent (Heads-up)'),
]


class NtfyLog(models.Model):
    _name = 'ntfy.log'
    _description = 'ntfy Notification Log'
    _order = 'sent_at desc, id desc'
    _rec_name = 'title'

    sent_at = fields.Datetime(
        string='Sent At',
        default=fields.Datetime.now,
        required=True,
        readonly=True,
        index=True,
    )
    topic = fields.Char(
        string='Topic',
        required=True,
        readonly=True,
        index=True,
    )
    title = fields.Char(
        string='Title',
        readonly=True,
    )
    message = fields.Text(
        string='Message',
        readonly=True,
    )
    priority = fields.Selection(
        selection=NTFY_PRIORITY_SELECTION,
        string='Priority',
        default='3',
        readonly=True,
    )
    tags = fields.Char(
        string='Tags',
        readonly=True,
    )
    click = fields.Char(
        string='Click URL',
        readonly=True,
    )
    status = fields.Selection(
        selection=[
            ('sent', 'Sent'),
            ('failed', 'Failed'),
        ],
        string='Status',
        required=True,
        readonly=True,
        index=True,
    )
    http_status = fields.Integer(
        string='HTTP Status Code',
        readonly=True,
    )
    error_message = fields.Text(
        string='Error Message',
        readonly=True,
    )
    user_id = fields.Many2one(
        comodel_name='res.users',
        string='Triggered By',
        default=lambda self: self.env.user,
        readonly=True,
        ondelete='set null',
    )
