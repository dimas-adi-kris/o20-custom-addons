# -*- coding: utf-8 -*-
import re

from odoo import _, api, fields, models

from .ntfy_log import NTFY_PRIORITY_SELECTION

_RECORD_PLACEHOLDER_RE = re.compile(r'\{record\.([a-zA-Z0-9_.]+)\}')


class IrActionsServer(models.Model):
    _inherit = 'ir.actions.server'

    state = fields.Selection(
        selection_add=[('ntfy', 'Send ntfy Notification')],
        ondelete={'ntfy': 'cascade'},
    )
    ntfy_topic = fields.Char(
        string='ntfy Topic',
        help='Leave empty to use the default topic configured in Settings.',
    )
    ntfy_title = fields.Char(
        string='Notification Title',
        help='Notification title. Supports safe record placeholders such as {record.display_name}.',
    )
    ntfy_message = fields.Text(
        string='Notification Message',
        help='Notification body. Supports safe record placeholders such as {record.display_name}.',
    )
    ntfy_priority = fields.Selection(
        selection=NTFY_PRIORITY_SELECTION,
        string='Priority',
        default='3',
        help='Priority 4-5 shows as heads-up notification in Android; 1-3 uses the normal channel.',
    )
    ntfy_tags = fields.Char(
        string='Tags',
        help='Comma-separated ntfy tags (e.g. workout, expense, screen).',
    )
    ntfy_click = fields.Char(
        string='Click URL',
        help='Optional URL or deep-link opened when tapping the notification.',
    )

    def _name_depends(self):
        return [*super()._name_depends(), 'ntfy_title']

    def _generate_action_name(self):
        self.ensure_one()
        if self.state == 'ntfy':
            if self.ntfy_title:
                return _('Send ntfy: %(title)s', title=self.ntfy_title)
            return _('Send ntfy Notification')
        return super()._generate_action_name()

    @api.model
    def _warning_depends(self):
        return [*super()._warning_depends(), 'state', 'ntfy_title', 'ntfy_message']

    def _get_warning_messages(self):
        self.ensure_one()
        warnings = super()._get_warning_messages()
        if self.state == 'ntfy' and not (self.ntfy_title or self.ntfy_message):
            warnings.append(_('Please configure a notification title or message.'))
        return warnings

    @api.model
    def _render_ntfy_template(self, template, record):
        """Safely interpolate {record.field} placeholders without eval."""
        if not template or not record:
            return template or ''

        def _replace(match):
            path = match.group(1)
            parts = path.split('.')
            if len(parts) > 3 or any(part.startswith('_') for part in parts):
                return match.group(0)
            current = record
            for part in parts:
                if not isinstance(current, models.BaseModel) or part not in current._fields:
                    return match.group(0)
                current = current[part]
                if not current:
                    return ''
            if isinstance(current, models.BaseModel):
                return ', '.join(current.mapped('display_name'))
            return str(current)

        return _RECORD_PLACEHOLDER_RE.sub(_replace, template)

    def _run_action_ntfy_multi(self, eval_context=None):
        if hasattr(self, '_is_recompute') and self._is_recompute():
            return False

        eval_context = eval_context or {}
        records = eval_context.get('records')
        if not records:
            records = eval_context.get('record')

        service = self.env['ntfy.service']
        priority = int(self.ntfy_priority or 3)

        if records:
            for record in records:
                service.send_notification(
                    title=self._render_ntfy_template(self.ntfy_title, record),
                    message=self._render_ntfy_template(self.ntfy_message, record),
                    topic=self.ntfy_topic or None,
                    priority=priority,
                    tags=self.ntfy_tags or None,
                    click=self._render_ntfy_template(self.ntfy_click, record) or None,
                )
        else:
            service.send_notification(
                title=self.ntfy_title or '',
                message=self.ntfy_message or '',
                topic=self.ntfy_topic or None,
                priority=priority,
                tags=self.ntfy_tags or None,
                click=self.ntfy_click or None,
            )
        return False
