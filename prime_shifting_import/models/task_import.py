import base64
import csv
import io
import re

from odoo import _, api, models
from odoo.exceptions import UserError, ValidationError

EMAIL_RE = re.compile(r'[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}')


class PrimeShiftingTaskImport(models.AbstractModel):
    _name = 'prime.shifting.task.import'
    _description = 'Create tasks from a file of customer emails'

    @api.model
    def _read_emails(self, filename, raw):
        name = (filename or '').lower()
        cells = []
        if name.endswith(('.xlsx', '.xlsm')):
            try:
                import openpyxl
            except ImportError:
                raise UserError(_('openpyxl is not installed on the server. Please upload a CSV file.'))
            wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
            for ws in wb.worksheets:
                for row in ws.iter_rows(values_only=True):
                    cells.extend(str(c) for c in row if c is not None)
        else:
            content = ''
            for enc in ('utf-8-sig', 'utf-16', 'latin-1'):
                try:
                    content = raw.decode(enc)
                    break
                except UnicodeError:
                    continue
            for row in csv.reader(io.StringIO(content)):
                cells.extend(row)
        emails, seen = [], set()
        for cell in cells:
            for mail in EMAIL_RE.findall(cell):
                if mail.lower() not in seen:
                    seen.add(mail.lower())
                    emails.append(mail)
        return emails

    @api.model
    def _name_from_email(self, email):
        local = email.split('@')[0]
        local = re.sub(r'\d+', ' ', local)
        local = re.sub(r'[._\-+]+', ' ', local)
        return ' '.join(local.split()).title() or email

    @api.model
    def _get_project_and_stage(self, project_id):
        Project = self.env['project.project']
        project = Project.browse(project_id).exists() if project_id else Project
        if not project:
            project = Project.search([('name', 'ilike', 'prime shifting')], limit=1)
        if not project:
            raise UserError(_('Project "Prime shifting" was not found.'))
        Stage = self.env['project.task.type']
        stage = Stage.search([('project_ids', 'in', project.id), ('name', '=ilike', 'open')], limit=1)
        if not stage:
            stage = Stage.search([('project_ids', 'in', project.id)], order='sequence, id', limit=1)
        if not stage:
            raise UserError(_('The project has no stages.'))
        return project, stage

    @api.model
    def import_file(self, filename, data_b64, project_id=False):
        """Called from the kanban Import button."""
        emails = self._read_emails(filename, base64.b64decode(data_b64))
        if not emails:
            raise UserError(_('No email addresses were found in the file.'))
        project, stage = self._get_project_and_stage(project_id)
        Task = self.env['project.task']
        Partner = self.env['res.partner']
        created, skipped, failed = 0, [], []
        # include archived/closed tasks so the same customer is never added twice
        Task = Task.with_context(active_test=False)
        for email in emails:
            partner = Partner.search([('email', '=ilike', email)], limit=1)
            name = partner.name if partner else self._name_from_email(email)

            # duplicate check: same customer (partner) OR same name in the project
            dup_domain = [('project_id', '=', project.id)]
            if partner:
                dup_domain += ['|', ('partner_id', '=', partner.id), ('name', '=ilike', name)]
            else:
                dup_domain += [('name', '=ilike', name)]
            if Task.search_count(dup_domain):
                skipped.append(name)
                continue

            vals = {
                'name': name,
                'project_id': project.id,
                'stage_id': stage.id,
                'description': '<p>Email: %s</p>' % email,
            }
            if partner:
                vals['partner_id'] = partner.id
            try:
                # savepoint: one rejected row must not cancel the whole import
                with self.env.cr.savepoint():
                    Task.create(vals)
                created += 1
            except (ValidationError, UserError) as e:
                failed.append('%s: %s' % (name, e.args[0] if e.args else e))
        return {'created': created, 'skipped': skipped, 'failed': failed, 'stage': stage.name}


    @api.model
    def move_open_to_data_cleaning(self, project_id=False, dry_run=True):
        """Open cards whose customer has no device, or only devices that
        are off, move to the 'Data Cleaning' stage."""
        if 'mis.device' not in self.env:
            raise UserError(_('The device model (mis.device) is not installed.'))
        project, open_stage = self._get_project_and_stage(project_id)
        target = self.env['project.task.type'].search([
            ('project_ids', 'in', project.id),
            ('name', '=ilike', 'data cleaning'),
        ], limit=1)
        if not target:
            raise UserError(_('Stage "Data Cleaning" was not found in project "%s".') % project.name)

        tasks = self.env['project.task'].search([
            ('project_id', '=', project.id),
            ('stage_id', '=', open_stage.id),
        ])

        devices = self.env['mis.device'].sudo().with_context(active_test=False).search([])
        has_any, has_on = set(), set()
        for dev in devices:
            working = bool(dev.active) and dev.state == 'active'
            for partner in (dev.customer_id | dev.customer_assigned_ids):
                ids = {partner.id, partner.commercial_partner_id.id}
                has_any |= ids
                if working:
                    has_on |= ids

        to_move = self.env['project.task']
        no_device, all_off, no_customer = [], [], []
        for task in tasks:
            partner = task.partner_id
            if not partner:
                no_customer.append(task.name)
                continue
            ids = {partner.id, partner.commercial_partner_id.id}
            if ids & has_on:
                continue
            to_move |= task
            (all_off if ids & has_any else no_device).append(task.name)

        if not dry_run and to_move:
            to_move.write({'stage_id': target.id})

        return {
            'count': len(to_move),
            'no_device': len(no_device),
            'all_off': len(all_off),
            'no_customer': len(no_customer),
            'open_total': len(tasks),
            'target': target.name,
            'sample': (no_device + all_off)[:10],
        }