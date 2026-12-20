"""Generates QuickBooks Desktop IIF exports (Invoices, Customers, Parts).

IIF is real but under-documented publicly - Intuit gates the authoritative
column list inside the application itself (the IIF Import Kit / in-product
help), and even the publicly available third-party references disagree or
have gaps on some columns. This generator uses the most-corroborated
column set found; treat it as best-effort until it's actually tested
against a real QuickBooks Desktop import - that test IS the real
verification step for this file, not anything checkable from code alone.

Plain Python string-building, not pandas: IIF's per-invoice
TRNS/SPL/ENDTRNS block structure doesn't map onto one flat table the way
a Customers or Items list does.
"""
from io import BytesIO


def _clean(value):
    """IIF is tab-delimited plain text - a literal tab or newline inside a
    free-text field (Memo, Description, address) would corrupt the column
    layout, so strip them rather than risk it."""
    if value is None:
        return ''
    return str(value).replace('\t', ' ').replace('\n', ' ').replace('\r', ' ').strip()


def _row(keyword, values):
    return '\t'.join([keyword] + [_clean(v) for v in values])


def _money(value):
    """Round to the cent - without this, float arithmetic on tax/discount
    adjustments prints values like -41.17000000000007 into the file."""
    return round(float(value or 0), 2)


def invoices_iif(invoices, *, ar_account, income_account):
    """One TRNS (posts to the AR account) + one SPL per line item (posts to
    the income account, negative) + ENDTRNS, per invoice. A single extra
    SPL line absorbs tax/discount so each transaction balances to zero,
    rather than requiring a separate Sales Tax Payable account setting
    just to get the math to close."""
    lines = [
        '!TRNS\tTRNSTYPE\tDATE\tACCNT\tNAME\tAMOUNT\tDOCNUM\tMEMO',
        '!SPL\tTRNSTYPE\tDATE\tACCNT\tNAME\tAMOUNT\tMEMO\tQNTY\tPRICE\tINVITEM\tTAXABLE',
        '!ENDTRNS',
    ]
    part_numbers = _part_number_map(invoices)
    for inv in invoices:
        customer_name = inv.bill_to_name or (inv.customer.name if inv.customer else '') or 'Walk-in Customer'
        date = inv.created_at.strftime('%m/%d/%Y') if inv.created_at else ''
        taxable = 'Y' if (inv.tax_rate or 0) > 0 else 'N'
        total = _money(inv.total)

        lines.append(_row('TRNS', ['INVOICE', date, ar_account, customer_name, total, inv.invoice_number, inv.notes or '']))

        line_sum = 0.0
        for li in inv.line_items:
            amount = _money(-float(li.line_total or 0))
            line_sum += amount
            item = _item_name(li, part_numbers)
            lines.append(_row('SPL', [
                'INVOICE', date, income_account, customer_name, amount,
                li.description or '', float(li.quantity or 0), _money(li.unit_price), item, taxable,
            ]))

        # Tax/discount are header-level in this app (not per-line) - fold
        # the difference into one more SPL line so TRNS + all SPLs sum to
        # exactly zero, which QuickBooks requires.
        adjustment = _money(-total - line_sum)
        if abs(adjustment) >= 0.01:
            lines.append(_row('SPL', [
                'INVOICE', date, income_account, customer_name, adjustment,
                'Tax/discount adjustment', '', '', '', taxable,
            ]))

        lines.append('ENDTRNS')

    return _to_buffer(lines)


def customers_iif(customers):
    header_cols = ['NAME', 'BADDR1', 'BADDR2', 'PHONE1', 'EMAIL', 'TAXABLE']
    lines = ['!CUST\t' + '\t'.join(header_cols)]
    for c in customers:
        lines.append(_row('CUST', [
            c.name, c.company or '', c.address or '', c.phone or '', c.email or '',
            'N' if c.tax_exempt else 'Y',
        ]))
    return _to_buffer(lines)


def parts_iif(parts, *, income_account):
    header_cols = ['NAME', 'INVITEMTYPE', 'DESC', 'PRICE', 'COST', 'ACCNT']
    lines = ['!INVITEM\t' + '\t'.join(header_cols)]
    for p in parts:
        sales_price = _money(p.extended_price if p.extended_price is not None else (p.retail_price or 0))
        lines.append(_row('INVITEM', [
            # Deliberately PART (Non-inventory Part), not INVENTORY - see
            # qb_csv_export.parts_csv for the same "don't double-track
            # quantity" reasoning. Confirmed against a real QuickBooks
            # Desktop export of hand-created test items: INVITEMTYPE is
            # 'PART' for Non-inventory Part, 'INVENTORY' for Inventory
            # Part (which also needs ASSETACCNT/COGSACCNT, not just
            # ACCNT) - this exact IIF import kit gates both out of its
            # public docs, so this was verified the same way, not found
            # in any doc.
            p.part_number, 'PART', p.description or '', sales_price, _money(p.dealer_cost), income_account,
        ]))
    return _to_buffer(lines)


def _part_number_map(invoices):
    from app.core.models import PartInventory
    part_ids = {li.part_inventory_id for inv in invoices for li in inv.line_items if li.part_inventory_id}
    if not part_ids:
        return {}
    return {p.id: p.part_number for p in PartInventory.query.filter(PartInventory.id.in_(part_ids)).all()}


def _item_name(line_item, part_numbers):
    if line_item.part_inventory_id and line_item.part_inventory_id in part_numbers:
        return part_numbers[line_item.part_inventory_id]
    return {'labor': 'Labor', 'whole_good': 'Whole Goods'}.get(line_item.line_type, 'Misc')


def _to_buffer(lines):
    buffer = BytesIO()
    buffer.write(('\n'.join(lines) + '\n').encode('ascii', errors='replace'))
    buffer.seek(0)
    return buffer
