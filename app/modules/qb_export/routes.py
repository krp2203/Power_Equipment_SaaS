from datetime import datetime, timedelta

from flask import render_template, request, redirect, url_for, flash, g, send_file
from flask_login import login_required
from sqlalchemy.orm.attributes import flag_modified

from . import qb_export_bp
from app.core.extensions import db
from app.core.models import Invoice, InvoiceLineItem, Customer, PartInventory
from app.core import qb_csv_export, qb_iif_export


@qb_export_bp.route('/')
@login_required
def index():
    org = g.current_org
    awaiting = (org.settings or {}).get('qb_awaiting_confirmation', {})
    return render_template(
        'qb_export/index.html',
        pending_invoices=Invoice.query.filter_by(organization_id=org.id, qb_exported_at=None)
            .filter(Invoice.status != 'void').count(),
        pending_customers=Customer.query.filter_by(organization_id=org.id, qb_exported_at=None).count(),
        pending_parts=_invoiced_parts_query(org.id).filter(PartInventory.qb_exported_at.is_(None)).count(),
        awaiting_invoices=bool(awaiting.get('invoices')),
        awaiting_customers=bool(awaiting.get('customers')),
        awaiting_parts=bool(awaiting.get('parts')),
    )


def _date_range_filter(query, date_column):
    """An explicit since/until range overrides the default "not yet
    exported" selection - lets a dealer re-export a specific period if
    something went wrong on the QuickBooks side."""
    since = request.form.get('since', '').strip()
    until = request.form.get('until', '').strip()
    if not since and not until:
        return None  # caller falls back to qb_exported_at IS NULL
    if since:
        query = query.filter(date_column >= datetime.strptime(since, '%Y-%m-%d'))
    if until:
        query = query.filter(date_column <= datetime.strptime(until, '%Y-%m-%d') + timedelta(days=1))
    return query


# QuickBooks Desktop's IIF importer confirmed (via a real test import) to
# choke on a batch this large ("Not enough disk space or too many records
# exist" - a notoriously misleading error that's really about record
# count here, not disk space): ~94k records / 5.1MB failed outright, 5
# records / 641 bytes imported instantly. Default every export to a
# batch no bigger than this unless a dealer explicitly asks for more -
# clicking Download repeatedly then naturally works through a large
# backlog in safe chunks instead of ever generating one giant file.
DEFAULT_BATCH_SIZE = 1000


def _apply_limit(query):
    """Caps the batch at an explicit 'Batch size' field if given, else the
    safe default above - independent of date range, since a date range is
    useless for picking a small batch out of records that were all
    touched on the same day (e.g. a single bulk parts import)."""
    raw = request.form.get('limit', '').strip()
    n = DEFAULT_BATCH_SIZE
    if raw:
        try:
            n = int(raw)
        except ValueError:
            pass
    return query.limit(max(1, n))


def _mark_only():
    """Which button was clicked - 'Download' (generate a file, never mark
    anything exported) or 'Mark as Exported' (no file, just marks the
    same selection exported). Keeping these as two distinct buttons - not
    one checkbox you had to decide on before trying anything - since
    "did this actually work in QuickBooks" is only knowable after you've
    tried the import, not at download time. A download is just a file;
    only a dealer who has actually gone and confirmed the import worked
    should ever cause records to drop off the 'not yet exported' list."""
    return request.form.get('action') == 'mark_exported'


def _mark_exported(records, now):
    for r in records:
        r.qb_exported_at = now
    db.session.commit()


def _set_awaiting_confirmation(org, kind, value):
    """Drives the card's "waiting on you" highlight - flips on the moment
    a batch is downloaded (so it's visually obvious there's an import to
    go finish/confirm) and clears the moment that same batch is marked
    exported. Stored on the org, not in the session, so it survives a
    page reload or coming back in a new tab later - exactly the gap
    between downloading a file and going to actually test-import it."""
    settings = org.settings or {}
    awaiting = settings.setdefault('qb_awaiting_confirmation', {})
    awaiting[kind] = value
    org.settings = settings
    flag_modified(org, 'settings')
    db.session.commit()


def _invoiced_parts_query(org_id):
    """Only parts that have actually been sold at least once - not the
    whole reference catalog. Confirmed the hard way: QuickBooks Pro/
    Premier hard-caps the combined Item list at 14,500 entries, so
    exporting an entire 90k+-part catalog as individual QuickBooks Items
    was never going to work regardless of batch size. A dealer's full
    catalog is a manufacturer/vendor price list, mostly parts that have
    never actually been stocked or sold - the set that's actually been
    invoiced is almost always a small fraction of it and (for any normal
    dealer) stays comfortably under that ceiling for a very long time."""
    invoiced_ids = (
        db.session.query(InvoiceLineItem.part_inventory_id)
        .join(Invoice, Invoice.id == InvoiceLineItem.invoice_id)
        .filter(Invoice.organization_id == org_id, Invoice.status != 'void',
                InvoiceLineItem.part_inventory_id.isnot(None))
        .distinct()
    )
    return PartInventory.query.filter(PartInventory.organization_id == org_id,
                                       PartInventory.id.in_(invoiced_ids))


@qb_export_bp.route('/invoices', methods=['POST'])
@login_required
def export_invoices():
    org = g.current_org
    fmt = request.form.get('format', 'csv')

    base = Invoice.query.filter_by(organization_id=org.id).filter(Invoice.status != 'void')
    query = _date_range_filter(base, Invoice.created_at)
    if query is None:
        query = base.filter(Invoice.qb_exported_at.is_(None))
    invoices = _apply_limit(query.order_by(Invoice.invoice_number)).all()

    if not invoices:
        flash('No invoices to export.', 'warning')
        return redirect(url_for('qb_export.index'))

    if _mark_only():
        _mark_exported(invoices, datetime.utcnow())
        _set_awaiting_confirmation(org, 'invoices', False)
        flash(f'Marked {len(invoices)} invoice(s) as exported.', 'success')
        return redirect(url_for('qb_export.index'))

    settings = org.settings or {}
    income_account = settings.get('qb_income_account') or 'Sales'
    ar_account = settings.get('qb_ar_account') or 'Accounts Receivable'

    if fmt == 'iif':
        buffer = qb_iif_export.invoices_iif(invoices, ar_account=ar_account, income_account=income_account)
        mimetype, ext = 'text/plain', 'iif'
    else:
        buffer = qb_csv_export.invoices_csv(invoices)
        mimetype, ext = 'text/csv', 'csv'

    _set_awaiting_confirmation(org, 'invoices', True)
    return send_file(buffer, mimetype=mimetype, as_attachment=True,
                      download_name=f"invoices-{datetime.utcnow().strftime('%Y%m%d-%H%M%S')}.{ext}")


@qb_export_bp.route('/customers', methods=['POST'])
@login_required
def export_customers():
    org = g.current_org
    fmt = request.form.get('format', 'csv')

    base = Customer.query.filter_by(organization_id=org.id)
    query = _date_range_filter(base, Customer.created_at)
    if query is None:
        query = base.filter(Customer.qb_exported_at.is_(None))
    customers = _apply_limit(query.order_by(Customer.last_name, Customer.first_name)).all()

    if not customers:
        flash('No customers to export.', 'warning')
        return redirect(url_for('qb_export.index'))

    if _mark_only():
        _mark_exported(customers, datetime.utcnow())
        _set_awaiting_confirmation(org, 'customers', False)
        flash(f'Marked {len(customers)} customer(s) as exported.', 'success')
        return redirect(url_for('qb_export.index'))

    if fmt == 'iif':
        buffer = qb_iif_export.customers_iif(customers)
        mimetype, ext = 'text/plain', 'iif'
    else:
        buffer = qb_csv_export.customers_csv(customers)
        mimetype, ext = 'text/csv', 'csv'

    _set_awaiting_confirmation(org, 'customers', True)
    return send_file(buffer, mimetype=mimetype, as_attachment=True,
                      download_name=f"customers-{datetime.utcnow().strftime('%Y%m%d-%H%M%S')}.{ext}")


@qb_export_bp.route('/parts', methods=['POST'])
@login_required
def export_parts():
    org = g.current_org
    fmt = request.form.get('format', 'csv')

    base = _invoiced_parts_query(org.id)
    query = _date_range_filter(base, PartInventory.updated_at)
    if query is None:
        query = base.filter(PartInventory.qb_exported_at.is_(None))
    parts = _apply_limit(query.order_by(PartInventory.part_number)).all()

    if not parts:
        flash('No parts to export.', 'warning')
        return redirect(url_for('qb_export.index'))

    if _mark_only():
        _mark_exported(parts, datetime.utcnow())
        _set_awaiting_confirmation(org, 'parts', False)
        flash(f'Marked {len(parts)} part(s) as exported.', 'success')
        return redirect(url_for('qb_export.index'))

    income_account = (org.settings or {}).get('qb_income_account') or 'Sales'

    if fmt == 'iif':
        buffer = qb_iif_export.parts_iif(parts, income_account=income_account)
        mimetype, ext = 'text/plain', 'iif'
    else:
        buffer = qb_csv_export.parts_csv(parts, income_account)
        mimetype, ext = 'text/csv', 'csv'

    _set_awaiting_confirmation(org, 'parts', True)
    return send_file(buffer, mimetype=mimetype, as_attachment=True,
                      download_name=f"parts-{datetime.utcnow().strftime('%Y%m%d-%H%M%S')}.{ext}")
