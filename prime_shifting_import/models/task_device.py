from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class ProjectTask(models.Model):
    _inherit = 'project.task'

    prime_device_ids = fields.Many2many(
        'mis.device', compute='_compute_prime_device_ids', string='Devices')
    prime_device_id = fields.Many2one(
        'mis.device', string='Device', copy=False, ondelete='set null')

    @api.depends('partner_id')
    def _compute_prime_device_ids(self):
        # active_test=False: archived devices are listed too (shown as not live)
        Device = self.env['mis.device'].sudo().with_context(active_test=False)
        for task in self:
            partner = task.partner_id
            if not partner:
                task.prime_device_ids = Device
                continue
            ids = list({partner.id, partner.commercial_partner_id.id})
            task.prime_device_ids = Device.search([
                '|',
                ('customer_id', 'in', ids),
                ('customer_assigned_ids', 'in', ids),
            ])


class MisDevice(models.Model):
    _inherit = 'mis.device'

    def action_create_prime_subtask(self):
        """Button on a device row in the task card: create a sub-task of that
        card for this device (or open the one that already exists)."""
        self.ensure_one()
        Task = self.env['project.task']
        task = Task.browse(self.env.context.get('prime_task_id') or 0).exists()
        if not task:
            raise UserError(_('Save the card first, then use the button on a device row.'))

        existing = Task.with_context(active_test=False).search([
            ('parent_id', '=', task.id),
            ('prime_device_id', '=', self.id),
        ], limit=1)
        if existing:
            return self._open_prime_task(existing)

        vals = {
            'name': _('Device %s') % (self.imei_no or self.id),
            'project_id': task.project_id.id,
            'parent_id': task.id,
            'stage_id': task.stage_id.id,
            'prime_device_id': self.id,
        }
        try:
            with self.env.cr.savepoint():
                sub = Task.create(vals)
        except ValidationError:
            # e.g. a rule that refuses the same customer twice in a project:
            # create the sub-task without a customer (it is linked to the card).
            with self.env.cr.savepoint():
                sub = Task.create(dict(vals, partner_id=False))
        return self._open_prime_task(sub)

    @api.model
    def _open_prime_task(self, task):
        return {
            'type': 'ir.actions.act_window',
            'name': task.name,
            'res_model': 'project.task',
            'res_id': task.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'current',
        }