"""PDF, Excel and Print on every Export International list (client, 7 Dec 2026: "print to PDF, print to Excel and print directly,
everywhere it is needed"). The list's own rows (the search and filters on screen, or only the ticked rows) and its visible columns,
read as the person who asks: nobody gets a row or a column they cannot open on screen. Dates are DD/MM/YYYY."""
import io
import json
from urllib.parse import quote

from odoo import api, fields, models, _
from odoo.exceptions import UserError

MAX_ROWS = 5000


class EiListPrint(models.AbstractModel):
    _name = 'ei.list.print'
    _description = 'Print or download a list'

    @api.model
    def _clean(self, payload):
        model = (payload or {}).get('model') or ''
        if not model.startswith('ei.') or model not in self.env:
            raise UserError(_("This list cannot be printed."))
        Model = self.env[model]
        Model.check_access('read')
        names = [f for f in (payload.get('fields') or []) if f in Model._fields and Model._fields[f].type not in ('binary', 'one2many', 'many2many')]
        if not names:
            names = ['display_name']
        raw = payload.get('order') or []
        if isinstance(raw, str):                 # already cleaned (the PDF engine passes the cleaned data back): "name asc, date desc"
            raw = [{'name': x.split()[0], 'asc': not x.strip().endswith('desc')} for x in raw.split(',') if x.strip()]
        order = ', '.join('%s %s' % (o['name'], 'asc' if o.get('asc', True) else 'desc') for o in raw
                          if isinstance(o, dict) and o.get('name') in Model._fields and Model._fields[o['name']].store) or None
        return {'model': model, 'domain': payload.get('domain') or [], 'ids': [int(i) for i in payload.get('ids') or []] or False,
                'fields': names, 'title': (payload.get('title') or Model._description or model)[:120], 'order': order}

    @api.model
    def _rows(self, data):
        """(columns, rows, totals): text, numbers kept as numbers, from the records the person can read."""
        Model = self.env[data['model']]
        recs = Model.browse(data['ids']).exists() if data['ids'] else Model.search(data['domain'], order=data['order'], limit=MAX_ROWS + 1)
        if len(recs) > MAX_ROWS:
            raise UserError(_("More than %s rows: narrow the list with a filter first.", MAX_ROWS))
        recs.check_access('read')
        fs = [Model._fields[n] for n in data['fields']]
        cols = [{'name': f.name, 'label': f._description_string(self.env), 'type': f.type,
                 'num': f.type in ('integer', 'float', 'monetary')} for f in fs]
        rows, totals = [], {c['name']: 0.0 for c in cols if c['type'] == 'monetary'}
        for r in recs:
            row = []
            for f, c in zip(fs, cols):
                v = r[f.name]
                if f.type == 'many2one':
                    row.append(v.display_name or '')
                elif f.type == 'date':
                    row.append(v.strftime('%d/%m/%Y') if v else '')
                elif f.type == 'datetime':
                    row.append(fields.Datetime.context_timestamp(r, v).strftime('%d/%m/%Y %H:%M') if v else '')
                elif f.type == 'selection':
                    row.append(dict(f._description_selection(self.env)).get(v, v or ''))
                elif f.type == 'boolean':
                    row.append('Yes' if v else '')
                elif f.type == 'monetary':
                    totals[f.name] += v or 0.0
                    row.append(v or 0.0)
                elif f.type in ('integer', 'float'):
                    row.append(v or 0)
                else:
                    row.append('' if v is False or v is None else str(v))
            rows.append(row)
        return cols, rows, totals

    @api.model
    def report_values(self, data):
        cols, rows, totals = self._rows(data)
        fmt = lambda v, c: ('{:,.2f}'.format(v) if c['type'] in ('monetary', 'float') else '{:,}'.format(v)) if c['num'] else v
        return {'title': data['title'], 'cols': cols, 'rows': [[fmt(v, c) for v, c in zip(r, cols)] for r in rows],
                'totals': ['{:,.2f}'.format(totals[c['name']]) if c['name'] in totals else '' for c in cols], 'count': len(rows),
                'has_totals': bool(totals), 'printed': fields.Datetime.context_timestamp(self, fields.Datetime.now()).strftime('%d/%m/%Y %H:%M'),
                'company': self.env.company.name, 'who': self.env.user.name}

    @api.model
    def pdf(self, payload):
        data = self._clean(payload)
        self._rows(data)                       # refused here (not in the PDF engine) when there is nothing the person may read
        return self.env.ref('ei_ui_theme.action_report_ei_list').report_action(None, data=data)

    @api.model
    def direct(self, payload):
        data = self._clean(payload)
        self._rows(data)
        return {'type': 'ir.actions.client', 'tag': 'ei_print_direct',
                'params': {'url': '/report/html/ei_ui_theme.report_ei_list?options=%s' % quote(json.dumps(data)), 'title': data['title']}}

    @api.model
    def excel(self, payload):
        import xlsxwriter
        data = self._clean(payload)
        cols, rows, totals = self._rows(data)
        buf = io.BytesIO()
        wb = xlsxwriter.Workbook(buf, {'in_memory': True})
        ws = wb.add_worksheet(data['title'][:31].replace('/', '-').replace(':', '').replace('?', '').replace('*', '')
                              .replace('[', '(').replace(']', ')') or 'List')
        bold = wb.add_format({'bold': True})
        head = wb.add_format({'bold': True, 'bg_color': '#E8ECF3', 'border': 1, 'text_wrap': True})
        money = wb.add_format({'num_format': '#,##0.00'})
        ws.write(0, 0, data['title'], bold)
        ws.write(1, 0, '%s - %s' % (self.env.company.name, fields.Datetime.context_timestamp(self, fields.Datetime.now()).strftime('%d/%m/%Y %H:%M')))
        for c, col in enumerate(cols):
            ws.write(3, c, col['label'], head)
            ws.set_column(c, c, 14 if col['num'] else 24)
        ws.freeze_panes(4, 0)
        for r, row in enumerate(rows, 4):
            for c, (v, col) in enumerate(zip(row, cols)):
                if col['num']:
                    ws.write_number(r, c, float(v or 0), money if col['type'] in ('monetary', 'float') else None)
                else:
                    ws.write(r, c, v)
        if totals:
            r = 4 + len(rows)
            ws.write(r, 0, _('Total'), bold)
            for c, col in enumerate(cols):
                if col['name'] in totals:
                    ws.write_number(r, c, totals[col['name']], wb.add_format({'bold': True, 'num_format': '#,##0.00'}))
        wb.close()
        att = self.env['ir.attachment'].create({'name': '%s.xlsx' % data['title'], 'raw': buf.getvalue(), 'res_model': False,
                                                'mimetype': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'})
        return {'type': 'ir.actions.act_url', 'url': '/web/content/%s?download=true' % att.id, 'target': 'download'}

    @api.model
    def direct_report(self, report_xmlid, ids):
        """Print directly a report that has an on-screen (html) version: the browser's print window opens on it."""
        rep = self.env.ref(report_xmlid)
        return {'type': 'ir.actions.client', 'tag': 'ei_print_direct',
                'params': {'url': '/report/html/%s/%s' % (rep.report_name, ','.join(str(i) for i in ids)), 'title': rep.name}}


class ReportEiList(models.AbstractModel):
    _name = 'report.ei_ui_theme.report_ei_list'
    _description = 'A list, printed'

    @api.model
    def _get_report_values(self, docids, data=None):
        P = self.env['ei.list.print']
        return {'d': P.report_values(P._clean(data or {}))}
