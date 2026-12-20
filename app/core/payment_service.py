"""Record-only payment tracking for Invoices - no card processor is called
here. Each dealer charges the card on whatever terminal/app they already
use; this just logs what was collected, supporting split/partial tenders
(e.g. $20 cash + $22 card on one $42 sale).

Sibling to invoicing_service.py/purchasing_service.py - same module-of-
functions convention, not a class.
"""
from datetime import datetime
from decimal import Decimal, InvalidOperation

from app.core.extensions import db

VALID_METHODS = ('cc', 'check', 'cash', 'other')


def remaining_balance(invoice):
    return (invoice.total or Decimal('0')) - (invoice.paid_amount or Decimal('0'))


def record_payment(invoice, method, amount, *, reference=None, tendered_amount=None, user=None):
    """Appends one InvoicePayment and recalculates the invoice's cache
    fields (paid_amount/status/payment_method/payment_reference/paid_at)
    from the full set of payments on file. Does not commit."""
    from app.core.models import InvoicePayment

    if method not in VALID_METHODS:
        raise ValueError(f"Unknown payment method: {method!r}")
    try:
        amount = Decimal(str(amount))
    except InvalidOperation:
        raise ValueError(f"Invalid payment amount: {amount!r}")
    if amount <= 0:
        raise ValueError("Payment amount must be positive")

    remaining = remaining_balance(invoice)
    if amount > remaining:
        raise ValueError(
            f"${amount:.2f} is more than the ${remaining:.2f} remaining on this invoice"
        )

    change_due = None
    if method == 'cash' and tendered_amount not in (None, ''):
        try:
            tendered_amount = Decimal(str(tendered_amount))
            change_due = tendered_amount - amount
            if change_due < 0:
                change_due = None  # tendered less than applied - not a real "change due"
        except InvalidOperation:
            tendered_amount = None
    else:
        tendered_amount = None

    payment = InvoicePayment(
        organization_id=invoice.organization_id,
        invoice_id=invoice.id,
        method=method,
        amount=amount,
        reference=(reference or '').strip() or None,
        tendered_amount=tendered_amount,
        change_due=change_due,
        received_at=datetime.utcnow(),
        received_by=user.id if user else None,
    )
    db.session.add(payment)
    db.session.flush()

    _recalculate_invoice_payment_state(invoice, latest_payment=payment)
    return payment


def _recalculate_invoice_payment_state(invoice, latest_payment):
    from app.core.models import InvoicePayment

    # A direct sum, not invoice.payments - that relationship collection, once
    # loaded, doesn't pick up rows added via a raw invoice_id= assignment
    # (no backref population happens), so a second record_payment() call in
    # the same request would otherwise see a stale, pre-this-row total.
    total_paid = db.session.query(db.func.coalesce(db.func.sum(InvoicePayment.amount), 0)) \
        .filter_by(invoice_id=invoice.id).scalar() or Decimal('0')
    invoice.paid_amount = total_paid

    if invoice.status == 'void':
        return  # a void invoice's status is never overwritten by payment activity

    if total_paid <= 0:
        invoice.status = 'unpaid'
        invoice.paid_at = None
    elif total_paid < (invoice.total or Decimal('0')):
        invoice.status = 'partial'
        invoice.paid_at = None
    else:
        invoice.status = 'paid'
        invoice.paid_at = invoice.paid_at or datetime.utcnow()

    # Cache fields mirror the most recent payment, for templates/emails that
    # still read these directly instead of looping invoice.payments.
    invoice.payment_method = latest_payment.method
    invoice.payment_reference = latest_payment.reference
