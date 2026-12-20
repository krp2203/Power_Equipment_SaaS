"""Generates QuickBooks Online-compatible CSV exports (Invoices, Customers,
Parts) for a dealer to batch-download and import - not a live API sync.

The Invoice/Parts column layout targets the schema documented by SaasAnt's
QuickBooks Online importer (verified against their published docs), not
QBO's own native CSV import - native invoice import caps at 100 invoices
and doesn't support discounts, and very likely can't be used at all once a
company has sales tax enabled, which most real dealers will have. The
resulting plain CSV can still be tried against QBO's native importer for a
dealer under those limits; it isn't SaasAnt-exclusive.
"""
from io import BytesIO

import pandas as pd


def _item_name_map(invoices):
    """InvoiceLineItem has no ORM relationship to PartInventory (only the
    raw part_inventory_id FK) - one bulk query for the whole export batch
    instead of a query per line item."""
    from app.core.models import PartInventory
    part_ids = {li.part_inventory_id for inv in invoices for li in inv.line_items if li.part_inventory_id}
    if not part_ids:
        return {}
    return {p.id: p.part_number for p in PartInventory.query.filter(PartInventory.id.in_(part_ids)).all()}


def _item_name(line_item, part_numbers):
    """A stable, non-exploding 'Product/Service' name for a QBO invoice
    line - a real part number when there is one, else a small fixed set of
    buckets by line_type, rather than one-off item names per sale."""
    if line_item.part_inventory_id and line_item.part_inventory_id in part_numbers:
        return part_numbers[line_item.part_inventory_id]
    return {'labor': 'Labor', 'whole_good': 'Whole Goods'}.get(line_item.line_type, 'Misc')


def invoices_csv(invoices):
    """One row per invoice line item; header-level fields (Invoice No,
    Customer, dates, discount, tax) repeat on every row of that invoice,
    per the SaasAnt multi-line convention (rows grouped purely by a
    repeated Invoice No column)."""
    part_numbers = _item_name_map(invoices)
    rows = []
    for inv in invoices:
        customer_name = inv.bill_to_name or (inv.customer.name if inv.customer else '') or 'Walk-in Customer'
        invoice_date = inv.created_at.strftime('%m/%d/%Y') if inv.created_at else ''
        taxable = 'Y' if (inv.tax_rate or 0) > 0 else 'N'
        for li in inv.line_items:
            rows.append({
                'Invoice No': inv.invoice_number,
                'Customer': customer_name,
                'Invoice Date': invoice_date,
                # No due-date/terms concept in this app yet - defaults to
                # the invoice date (fine for the walk-in/COD sales this
                # app is mostly used for).
                'Due Date': invoice_date,
                'Memo': inv.notes or '',
                'Product/Service': _item_name(li, part_numbers),
                'Product/Service Description': li.description or '',
                'Product/Service Quantity': float(li.quantity or 0),
                'Product/Service Rate': float(li.unit_price or 0),
                'Product/Service Amount': float(li.line_total or 0),
                'Product/Service Taxable': taxable,
                'Discount Amount': float(inv.discount_amount or 0),
                'Sales Tax Amount': float(inv.tax_amount or 0),
            })
    return _to_csv_buffer(rows, columns=[
        'Invoice No', 'Customer', 'Invoice Date', 'Due Date', 'Memo',
        'Product/Service', 'Product/Service Description', 'Product/Service Quantity',
        'Product/Service Rate', 'Product/Service Amount', 'Product/Service Taxable',
        'Discount Amount', 'Sales Tax Amount',
    ])


def customers_csv(customers):
    rows = [{
        'Customer': c.name,
        'Company': c.company or '',
        'Email': c.email or '',
        'Phone': c.phone or '',
        # This app only has one free-text address field, not separate
        # street/city/state/zip - the whole thing goes in Bill Street; a
        # dealer can tidy it up in QuickBooks if they care to.
        'Bill Street': c.address or '',
    } for c in customers]
    return _to_csv_buffer(rows, columns=['Customer', 'Company', 'Email', 'Phone', 'Bill Street'])


def parts_csv(parts, income_account):
    rows = [{
        'Product/Service': p.part_number,
        # Deliberately Non-inventory, not Inventory - this app is already
        # the real inventory system of record (stock_on_hand); exporting
        # as a QuickBooks Inventory-type item would make QuickBooks try to
        # independently track quantity, creating a stock-count fight
        # between two systems of record.
        'Type': 'Non-inventory Part',
        'Description': p.description or '',
        'Sales Price': float(p.extended_price if p.extended_price is not None else (p.retail_price or 0)),
        'Cost': float(p.dealer_cost or 0),
        'Income Account': income_account,
    } for p in parts]
    return _to_csv_buffer(rows, columns=['Product/Service', 'Type', 'Description', 'Sales Price', 'Cost', 'Income Account'])


def _to_csv_buffer(rows, columns):
    df = pd.DataFrame(rows, columns=columns)
    buffer = BytesIO()
    df.to_csv(buffer, index=False)
    buffer.seek(0)
    return buffer
