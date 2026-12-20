from flask import render_template, request, flash, redirect, url_for, g, abort
from flask_login import login_required, current_user
from datetime import datetime
from decimal import Decimal, InvalidOperation
from . import service_tickets_bp
from app.core.extensions import db
from app.core.models import (ServiceTicket, ServiceTicketPart, ServiceTicketLabor, ServiceTicketNote,
                             ServiceTicketRepair, CommunicationLog, Customer, Unit, User, PartInventory)
from app.core.pricing_service import effective_unit_price
from app.core.roles import role_required, can_send_customer_comms, can_manage_tickets
from app.core import audit

# Received: intake only. Estimate/Waiting Approval/Approved: pricing drafted,
# sent to the customer, and approved, before work starts. In Progress/
# Waiting on Parts/Ready for Pickup/Closed: unchanged from before.
STATUSES = ['Received', 'Estimate', 'Waiting Approval', 'Approved',
            'In Progress', 'Waiting on Parts', 'Ready for Pickup', 'Closed']


@service_tickets_bp.route('/')
@login_required
def index():
    status_filter = request.args.get('status', 'Open')
    q = request.args.get('q', '').strip()
    org_id = g.current_org_id

    # A technician only sees their own queue, UNLESS the org has no Service
    # Manager at all - same "solo shop" rule as can_manage_tickets, since a
    # lone tech running the whole shop needs to see unassigned tickets too,
    # not just ones already assigned to them.
    restricted_to_self = current_user.role == 'technician' and not can_manage_tickets(current_user, org_id)

    query = ServiceTicket.query.filter_by(organization_id=org_id)
    if status_filter == 'Open':
        query = query.filter(ServiceTicket.status != 'Closed')
    elif status_filter != 'All':
        query = query.filter_by(status=status_filter)

    if restricted_to_self:
        query = query.filter(ServiceTicket.technician_id == current_user.id)
        tech_filter = str(current_user.id)
    else:
        tech_filter = request.args.get('tech', '').strip()
        if tech_filter == 'unassigned':
            query = query.filter(ServiceTicket.technician_id.is_(None))
        elif tech_filter:
            query = query.filter(ServiceTicket.technician_id == int(tech_filter))

    if q:
        like = f'%{q}%'
        query = (query.outerjoin(Customer, ServiceTicket.customer_id == Customer.id)
                 .outerjoin(Unit, ServiceTicket.unit_id == Unit.id)
                 .filter(db.or_(
                     Customer.first_name.ilike(like), Customer.last_name.ilike(like),
                     Customer.company.ilike(like), Unit.serial_number.ilike(like),
                 )))

    tickets = query.order_by(ServiceTicket.intake_date.desc()).limit(200).all()
    return render_template('service_tickets/index.html', tickets=tickets, status_filter=status_filter,
                            statuses=STATUSES, q=q, restricted_to_self=restricted_to_self,
                            tech_filter=tech_filter, technicians=_technicians(org_id))


@service_tickets_bp.route('/create', methods=['GET', 'POST'])
@login_required
def create():
    org_id = g.current_org_id
    if request.method == 'POST':
        customer_id = request.form.get('customer_id', '').strip()
        unit_id = request.form.get('unit_id', '').strip()
        technician_id = request.form.get('technician_id', '').strip()

        ticket = ServiceTicket(
            organization_id=org_id,
            customer_id=int(customer_id) if customer_id else None,
            unit_id=int(unit_id) if unit_id else None,
            technician_id=int(technician_id) if technician_id else None,
            reported_issue=request.form.get('reported_issue', '').strip(),
            status='Received',
        )
        db.session.add(ticket)
        db.session.commit()
        flash(f"Service Ticket #{ticket.id} created.", "success")
        return redirect(url_for('service_tickets.view', ticket_id=ticket.id))

    customers = Customer.query.filter_by(organization_id=org_id).order_by(Customer.last_name, Customer.first_name).all()
    technicians = _technicians(org_id)
    # Pre-selected when arriving from a specific unit (e.g. equipment.index's
    # "Start Service Ticket" button) - optional, both default to unset.
    prefill_unit_id = request.args.get('unit_id', type=int)
    prefill_customer_id = request.args.get('customer_id', type=int)
    prefill_customer = None
    if prefill_customer_id:
        c = Customer.query.filter_by(id=prefill_customer_id, organization_id=org_id).first()
        if c:
            prefill_customer = {
                'id': c.id, 'name': c.name, 'company': c.company or '', 'phone': c.phone or '',
                'address': c.address or '', 'email': c.email or '', 'tax_exempt': c.tax_exempt,
                'default_discount_percent': float(c.default_discount_percent) if c.default_discount_percent is not None else None,
            }
    # Equipment is loaded on demand once a customer is picked (equipment.for_customer).
    return render_template('service_tickets/create.html', customers=customers, technicians=technicians,
                            prefill_unit_id=prefill_unit_id, prefill_customer=prefill_customer)


def _technicians(org_id):
    """Users eligible to be assigned a ticket: anyone tagged Technician, plus Admins."""
    return (User.query
            .filter(User.organization_id == org_id, User.role.in_(['technician', 'admin']))
            .order_by(User.last_name, User.first_name, User.username)
            .all())


def _reject_if_closed(ticket):
    """Guards the ticket's actual work content (parts/labor/repairs,
    reported issue, technician/equipment assignment) once it's Closed -
    reopening it (changing status away from Closed) is still always
    allowed, as are notes/communications/the review flag."""
    if ticket.status == 'Closed':
        flash("This ticket is closed - reopen it (change its status) before making changes.", 'danger')
        return redirect(url_for('service_tickets.view', ticket_id=ticket.id))
    return None


def _service_units(org_id, customer_id=None):
    """Equipment eligible to attach to a service ticket: customer-owned machines,
    NOT the dealer's for-sale whole-goods inventory. Scoped to one customer when given."""
    q = Unit.query.filter(Unit.organization_id == org_id, Unit.is_inventory.isnot(True))
    if customer_id:
        q = q.filter(Unit.customer_id == customer_id)
    return q.order_by(Unit.manufacturer, Unit.model_number).all()


@service_tickets_bp.route('/<int:ticket_id>')
@login_required
def view(ticket_id):
    ticket = ServiceTicket.query.filter_by(id=ticket_id, organization_id=g.current_org_id).first_or_404()
    # Refused repairs' parts/labor stay on the ticket (so the record of what
    # was quoted isn't lost) but never count toward "ready to invoice".
    uninvoiced_parts = [p for p in ticket.parts_used if not p.invoiced and not p.is_refused]
    uninvoiced_labor = [l for l in ticket.labor_entries if not l.invoiced and not l.is_refused]
    technicians = _technicians(g.current_org_id)
    # Change-equipment dropdown: scope to the ticket's customer when it has one.
    units = _service_units(g.current_org_id, customer_id=ticket.customer_id)
    # Keep the ticket's current equipment in the list even if it's owned by
    # someone else or since moved into for-sale inventory.
    if ticket.unit and ticket.unit not in units:
        units = [ticket.unit] + units

    # Parts/labor not assigned to any specific repair - the "General /
    # Unassigned" bucket shown alongside ticket.repairs in the template.
    unassigned_parts = [p for p in ticket.parts_used if p.repair_id is None]
    unassigned_labor = [l for l in ticket.labor_entries if l.repair_id is None]
    unassigned_subtotal = (
        sum((p.quantity * p.cost_at_time_of_use for p in unassigned_parts), Decimal('0'))
        + sum((l.hours_spent * l.rate_at_time_of_log for l in unassigned_labor), Decimal('0'))
    )

    # One-hop prefill from the Inventory lookup page's "Attach to Ticket" action.
    prefill_part = None
    prefill_part_price = None
    prefill_qty = request.args.get('prefill_qty', 1, type=int)
    prefill_part_id = request.args.get('prefill_part_id', type=int)
    if prefill_part_id:
        prefill_part = PartInventory.query.filter_by(id=prefill_part_id, organization_id=g.current_org_id).first()
        if prefill_part:
            prefill_part_price = effective_unit_price(prefill_part)

    return render_template('service_tickets/detail.html', ticket=ticket, statuses=STATUSES,
                            technicians=technicians, units=units,
                            uninvoiced_parts=uninvoiced_parts, uninvoiced_labor=uninvoiced_labor,
                            unassigned_parts=unassigned_parts, unassigned_labor=unassigned_labor,
                            unassigned_subtotal=unassigned_subtotal,
                            prefill_part=prefill_part, prefill_qty=prefill_qty, prefill_part_price=prefill_part_price,
                            can_send_comms=can_send_customer_comms(current_user),
                            can_manage_ticket=can_manage_tickets(current_user, g.current_org_id),
                            can_edit_work=(current_user.role in ('admin', 'service_manager', 'technician')),
                            ticket_closed=(ticket.status == 'Closed'),
                            ticket_history=_ticket_history(ticket.id))


def _ticket_history(ticket_id):
    from app.core.models import AuditLog
    return (AuditLog.query
            .filter_by(organization_id=g.current_org_id, resource_type='ServiceTicket', resource_id=str(ticket_id))
            .order_by(AuditLog.timestamp)
            .all())


@service_tickets_bp.route('/<int:ticket_id>/status', methods=['POST'])
@login_required
def update_status(ticket_id):
    if not can_manage_tickets(current_user, g.current_org_id):
        abort(403)
    ticket = ServiceTicket.query.filter_by(id=ticket_id, organization_id=g.current_org_id).first_or_404()
    new_status = request.form.get('status')
    if new_status in STATUSES:
        old_status = ticket.status
        ticket.status = new_status
        if new_status == 'Closed':
            ticket.closed_date = datetime.utcnow()
        audit.record_change('ServiceTicket', ticket.id, 'status', old_status, new_status,
                             org_id=g.current_org_id, user_id=current_user.id)
        db.session.commit()
        flash(f"Status updated to {new_status}.", "success")
    return redirect(url_for('service_tickets.view', ticket_id=ticket.id))


@service_tickets_bp.route('/<int:ticket_id>/technician', methods=['POST'])
@login_required
def update_technician(ticket_id):
    if not can_manage_tickets(current_user, g.current_org_id):
        abort(403)
    ticket = ServiceTicket.query.filter_by(id=ticket_id, organization_id=g.current_org_id).first_or_404()
    guard = _reject_if_closed(ticket)
    if guard:
        return guard
    tech_id = request.form.get('technician_id', '').strip()
    if tech_id:
        tech = User.query.filter_by(id=int(tech_id), organization_id=g.current_org_id).first()
        if not tech:
            flash('Technician not found.', 'danger')
            return redirect(url_for('service_tickets.view', ticket_id=ticket.id))
        ticket.technician_id = tech.id
        tech_name = " ".join(p for p in [tech.first_name, tech.last_name] if p) or tech.username
        flash(f"Assigned to {tech_name}.", 'success')
    else:
        ticket.technician_id = None
        flash('Ticket unassigned.', 'success')
    db.session.commit()
    return redirect(url_for('service_tickets.view', ticket_id=ticket.id))


@service_tickets_bp.route('/<int:ticket_id>/reported-issue', methods=['POST'])
@login_required
@role_required('service_manager', 'technician')
def update_reported_issue(ticket_id):
    """Edits 'work requested' - audit-logged (old -> new) rather than a
    silent overwrite, per the service-manager/technician workflow."""
    ticket = ServiceTicket.query.filter_by(id=ticket_id, organization_id=g.current_org_id).first_or_404()
    guard = _reject_if_closed(ticket)
    if guard:
        return guard
    new_text = request.form.get('reported_issue', '').strip()
    old_text = ticket.reported_issue or ''
    if new_text != old_text:
        ticket.reported_issue = new_text
        audit.record_change('ServiceTicket', ticket.id, 'reported_issue', old_text, new_text,
                             org_id=g.current_org_id, user_id=current_user.id)
        db.session.commit()
        flash('Reported issue updated.', 'success')
    return redirect(url_for('service_tickets.view', ticket_id=ticket.id) + '#reported-issue')


@service_tickets_bp.route('/<int:ticket_id>/flag-review', methods=['POST'])
@login_required
def flag_for_review(ticket_id):
    """Any staff - typically a technician - can flag a ticket for the
    service manager's attention without needing elevated permissions."""
    ticket = ServiceTicket.query.filter_by(id=ticket_id, organization_id=g.current_org_id).first_or_404()
    ticket.needs_review = True
    ticket.review_note = request.form.get('review_note', '').strip() or None
    db.session.commit()
    flash('Flagged for service manager review.', 'success')
    return redirect(url_for('service_tickets.view', ticket_id=ticket.id))


@service_tickets_bp.route('/<int:ticket_id>/clear-review', methods=['POST'])
@login_required
def clear_review_flag(ticket_id):
    if not can_manage_tickets(current_user, g.current_org_id):
        abort(403)
    ticket = ServiceTicket.query.filter_by(id=ticket_id, organization_id=g.current_org_id).first_or_404()
    ticket.needs_review = False
    ticket.review_note = None
    db.session.commit()
    flash('Review flag cleared.', 'success')
    return redirect(url_for('service_tickets.view', ticket_id=ticket.id))


# ====== REPAIRS (distinct jobs within a ticket - e.g. "General Service" vs "Carb Overhaul") ======

@service_tickets_bp.route('/<int:ticket_id>/repairs/add', methods=['POST'])
@login_required
@role_required('service_manager', 'technician')
def add_repair(ticket_id):
    ticket = ServiceTicket.query.filter_by(id=ticket_id, organization_id=g.current_org_id).first_or_404()
    guard = _reject_if_closed(ticket)
    if guard:
        return guard
    name = request.form.get('name', '').strip()
    if not name:
        flash('Give the repair a name.', 'danger')
        return redirect(url_for('service_tickets.view', ticket_id=ticket.id))
    max_sort = db.session.query(db.func.max(ServiceTicketRepair.sort_order)).filter_by(service_ticket_id=ticket.id).scalar() or 0
    repair = ServiceTicketRepair(
        organization_id=g.current_org_id, service_ticket_id=ticket.id, name=name,
        sort_order=max_sort + 1, created_by=current_user.id,
    )
    db.session.add(repair)
    db.session.commit()
    flash(f'Repair "{name}" added.', 'success')
    return redirect(url_for('service_tickets.view', ticket_id=ticket.id))


@service_tickets_bp.route('/<int:ticket_id>/repairs/<int:repair_id>/edit', methods=['POST'])
@login_required
@role_required('service_manager', 'technician')
def edit_repair(ticket_id, repair_id):
    ticket = ServiceTicket.query.filter_by(id=ticket_id, organization_id=g.current_org_id).first_or_404()
    guard = _reject_if_closed(ticket)
    if guard:
        return guard
    repair = ServiceTicketRepair.query.filter_by(id=repair_id, service_ticket_id=ticket.id).first_or_404()
    name = request.form.get('name', '').strip()
    if name:
        repair.name = name
    repair.work_performed = request.form.get('work_performed', '').strip() or None
    # A checkbox sends nothing at all when unchecked (not "0"), so presence
    # of the field is what matters here, not its literal value.
    if request.form.get('mark_completed') and not repair.completed_at:
        repair.completed_at = datetime.utcnow()
    elif not request.form.get('mark_completed'):
        repair.completed_at = None
    db.session.commit()
    flash(f'Repair "{repair.name}" updated.', 'success')
    return redirect(url_for('service_tickets.view', ticket_id=ticket.id))


@service_tickets_bp.route('/<int:ticket_id>/repairs/<int:repair_id>/approval', methods=['POST'])
@login_required
@role_required('service_manager', 'technician')
def set_repair_approval(ticket_id, repair_id):
    """Records the customer's decision on one specific repair - approved or
    refused - separately from the ticket's overall status and from the
    tech's own "completed" flag. A refused repair's parts/labor are excluded
    from invoicing (see pos.new_service_invoice / service_tickets.view)."""
    ticket = ServiceTicket.query.filter_by(id=ticket_id, organization_id=g.current_org_id).first_or_404()
    guard = _reject_if_closed(ticket)
    if guard:
        return guard
    repair = ServiceTicketRepair.query.filter_by(id=repair_id, service_ticket_id=ticket.id).first_or_404()
    status = request.form.get('approval_status', '').strip()
    if status not in ('pending', 'approved', 'refused'):
        flash('Invalid approval status.', 'danger')
        return redirect(url_for('service_tickets.view', ticket_id=ticket.id))
    repair.approval_status = status
    db.session.commit()
    flash(f'Repair "{repair.name}" marked {status}.', 'success')
    return redirect(url_for('service_tickets.view', ticket_id=ticket.id))


@service_tickets_bp.route('/<int:ticket_id>/repairs/<int:repair_id>/delete', methods=['POST'])
@login_required
@role_required('service_manager')
def delete_repair(ticket_id, repair_id):
    ticket = ServiceTicket.query.filter_by(id=ticket_id, organization_id=g.current_org_id).first_or_404()
    guard = _reject_if_closed(ticket)
    if guard:
        return guard
    repair = ServiceTicketRepair.query.filter_by(id=repair_id, service_ticket_id=ticket.id).first_or_404()
    if any(p.invoiced for p in repair.parts) or any(l.invoiced for l in repair.labor_entries):
        flash("Can't delete a repair with already-invoiced parts/labor.", 'danger')
        return redirect(url_for('service_tickets.view', ticket_id=ticket.id))
    # Orphan its parts/labor back to "General / Unassigned" rather than
    # cascade-deleting them - deleting a repair shouldn't delete real work.
    for p in repair.parts:
        p.repair_id = None
    for l in repair.labor_entries:
        l.repair_id = None
    db.session.delete(repair)
    db.session.commit()
    flash('Repair deleted.', 'success')
    return redirect(url_for('service_tickets.view', ticket_id=ticket.id))


# ====== CUSTOMER COMMUNICATIONS (calls/emails/texts, logged) ======

@service_tickets_bp.route('/<int:ticket_id>/communications/log', methods=['POST'])
@login_required
def log_communication(ticket_id):
    """Manual log entry - a call made, or any channel noted by hand.
    channel='text' is accepted here (a staff member texting from their own
    phone and logging it) even though there's no automated send path yet."""
    ticket = ServiceTicket.query.filter_by(id=ticket_id, organization_id=g.current_org_id).first_or_404()
    channel = request.form.get('channel', '').strip()
    if channel not in ('call', 'email', 'text'):
        flash('Select a channel.', 'danger')
        return redirect(url_for('service_tickets.view', ticket_id=ticket.id) + '#communications')
    db.session.add(CommunicationLog(
        organization_id=g.current_org_id, customer_id=ticket.customer_id, service_ticket_id=ticket.id,
        channel=channel, direction=request.form.get('direction', 'outbound'),
        subject=request.form.get('subject', '').strip() or None,
        body=request.form.get('body', '').strip() or None,
        recipient=request.form.get('recipient', '').strip() or None,
        user_id=current_user.id,
    ))
    db.session.commit()
    flash('Communication logged.', 'success')
    return redirect(url_for('service_tickets.view', ticket_id=ticket.id) + '#communications')


@service_tickets_bp.route('/<int:ticket_id>/communications/email', methods=['POST'])
@login_required
def email_ticket_update(ticket_id):
    """Emails the customer an estimate or a work-performed update, gated by
    can_send_customer_comms (admin/service_manager always, or a technician
    an admin has explicitly flagged) - checked here server-side, not just
    hidden client-side."""
    if not can_send_customer_comms(current_user):
        abort(403)
    ticket = ServiceTicket.query.filter_by(id=ticket_id, organization_id=g.current_org_id).first_or_404()
    kind = request.form.get('kind', 'update')
    recipient = request.form.get('recipient_email', '').strip() or (ticket.customer.email if ticket.customer else '')
    if not recipient:
        flash('No email on file - enter one to send.', 'danger')
        return redirect(url_for('service_tickets.view', ticket_id=ticket.id) + '#communications')

    from app.core.email import send_service_ticket_email
    ok = send_service_ticket_email(ticket, recipient, g.current_org, kind=kind)
    if ok:
        db.session.add(CommunicationLog(
            organization_id=g.current_org_id, customer_id=ticket.customer_id, service_ticket_id=ticket.id,
            channel='email', direction='outbound',
            subject=f"{'Estimate' if kind == 'estimate' else 'Service Update'} - Ticket #{ticket.id}",
            recipient=recipient, user_id=current_user.id,
        ))
        db.session.commit()
        flash(f'{"Estimate" if kind == "estimate" else "Update"} emailed to {recipient}.', 'success')
    else:
        flash(f'Could not send the email to {recipient}. Check the mail configuration and try again.', 'danger')
    return redirect(url_for('service_tickets.view', ticket_id=ticket.id) + '#communications')


@service_tickets_bp.route('/<int:ticket_id>/unit', methods=['POST'])
@login_required
def update_unit(ticket_id):
    ticket = ServiceTicket.query.filter_by(id=ticket_id, organization_id=g.current_org_id).first_or_404()
    guard = _reject_if_closed(ticket)
    if guard:
        return guard
    unit_id = request.form.get('unit_id', '').strip()
    if unit_id:
        unit = Unit.query.filter_by(id=int(unit_id), organization_id=g.current_org_id).first()
        if not unit:
            flash('Equipment not found.', 'danger')
            return redirect(url_for('service_tickets.view', ticket_id=ticket.id))
        ticket.unit_id = unit.id
        # Keep the equipment tied to this ticket's customer if it isn't already.
        if ticket.customer_id and not unit.customer_id:
            unit.customer_id = ticket.customer_id
        flash('Equipment attached to ticket.', 'success')
    else:
        ticket.unit_id = None
        flash('Equipment detached from ticket.', 'success')
    db.session.commit()
    return redirect(url_for('service_tickets.view', ticket_id=ticket.id))


@service_tickets_bp.route('/equipment/quick-add', methods=['POST'])
@login_required
def equipment_quick_add():
    """AJAX inline-add of a new Unit/equipment from the service-ticket screens."""
    manufacturer = request.form.get('manufacturer', '').strip()
    model_number = request.form.get('model_number', '').strip()
    serial_number = request.form.get('serial_number', '').strip()
    if not manufacturer and not model_number and not serial_number:
        return {'error': 'Enter at least a manufacturer, model, or serial number.'}, 400

    customer_id = request.form.get('customer_id', '').strip()
    customer = None
    if customer_id:
        customer = Customer.query.filter_by(id=int(customer_id), organization_id=g.current_org_id).first()

    if serial_number:
        existing = Unit.query.filter_by(serial_number=serial_number, organization_id=g.current_org_id).first()
        if existing:
            return {'error': f'Equipment with serial "{serial_number}" already exists.'}, 400

    unit = Unit(
        organization_id=g.current_org_id,
        manufacturer=manufacturer or None,
        model_number=model_number or None,
        serial_number=serial_number or None,
        type=request.form.get('type', '').strip() or None,
        unit_hours=request.form.get('unit_hours', '').strip() or None,
        customer_id=customer.id if customer else None,
        is_owned=True,
    )
    if customer:
        unit.owner_name = customer.name
        unit.owner_company = customer.company
        unit.owner_phone = customer.phone
        unit.owner_email = customer.email
    db.session.add(unit)
    db.session.commit()

    label_bits = [b for b in [unit.manufacturer, unit.model_number] if b]
    label = ' '.join(label_bits) or 'Equipment'
    if unit.serial_number:
        label += f' - SN {unit.serial_number}'
    return {'id': unit.id, 'label': label}


@service_tickets_bp.route('/<int:ticket_id>/notes', methods=['POST'])
@login_required
def add_note(ticket_id):
    ticket = ServiceTicket.query.filter_by(id=ticket_id, organization_id=g.current_org_id).first_or_404()
    body = request.form.get('body', '').strip()
    if not body:
        flash("Type a note before saving.", "warning")
        return redirect(url_for('service_tickets.view', ticket_id=ticket.id))
    db.session.add(ServiceTicketNote(
        organization_id=g.current_org_id, service_ticket_id=ticket.id,
        user_id=current_user.id, body=body,
        internal_only=bool(request.form.get('internal_only')),
    ))
    db.session.commit()
    flash("Note added.", "success")
    return redirect(url_for('service_tickets.view', ticket_id=ticket.id) + '#notes')


@service_tickets_bp.route('/<int:ticket_id>/parts/add', methods=['POST'])
@login_required
@role_required('service_manager', 'technician')
def add_part(ticket_id):
    ticket = ServiceTicket.query.filter_by(id=ticket_id, organization_id=g.current_org_id).first_or_404()
    guard = _reject_if_closed(ticket)
    if guard:
        return guard

    part_inventory_id = request.form.get('part_inventory_id', '').strip()
    force = request.form.get('force_in_hand') in ('1', 'on', 'true', 'yes')
    try:
        quantity = int(request.form.get('quantity', 1))
    except ValueError:
        flash('Quantity must be a number.', 'danger')
        return redirect(url_for('service_tickets.view', ticket_id=ticket_id))

    # Optional price override - lets the counter charge a price other than the
    # catalog price (a special-order part that's gone up, a known price change
    # not yet reflected in inventory, etc.) without editing the part record.
    price_override = None
    override_raw = request.form.get('unit_price', '').strip()
    if override_raw:
        try:
            price_override = Decimal(override_raw)
        except InvalidOperation:
            price_override = None

    repair_id = request.form.get('repair_id', '').strip()
    stp = ServiceTicketPart(
        organization_id=g.current_org_id, service_ticket_id=ticket.id,
        quantity=quantity, repair_id=int(repair_id) if repair_id else None,
    )

    if part_inventory_id:
        part = PartInventory.query.filter_by(id=int(part_inventory_id), organization_id=g.current_org_id).first()
        if not part:
            flash('Part not found.', 'danger')
            return redirect(url_for('service_tickets.view', ticket_id=ticket_id))
        stp.part_number = part.part_number
        stp.cost_at_time_of_use = price_override if price_override is not None else effective_unit_price(part)
        stp.description_at_time_of_use = part.description or part.part_number
        stp.part_inventory_id = part.id
        db.session.add(stp)

        from app.core.purchasing_service import apply_part_sale
        po_line, vendor, short, _taken = apply_part_sale(
            g.current_org_id, part, quantity, force=force, service_ticket_id=ticket.id)

        if force:
            db.session.commit()
            neg = (part.stock_on_hand or 0) < 0
            flash(f"Part added (forced sale). {part.part_number} stock is now {part.stock_on_hand}."
                  + (" It's on the Negative Stock report to reconcile." if neg else ""),
                  'warning' if neg else 'success')
        elif po_line:
            db.session.flush()
            stp.po_line_item_id = po_line.id
            if ticket.status in ('Received', 'In Progress'):
                old_status = ticket.status
                ticket.status = 'Waiting on Parts'
                audit.record_change('ServiceTicket', ticket.id, 'status', old_status, 'Waiting on Parts',
                                     org_id=g.current_org_id, user_id=current_user.id)
            db.session.commit()
            flash(f"Part added. {short} special-ordered from {vendor.name} "
                  f"(draft PO #{po_line.purchase_order.po_number}).", 'info')
        elif short > 0:
            db.session.commit()
            flash(f"Part added, but {short} short on stock and no vendor is set for "
                  f"'{part.manufacturer or 'this manufacturer'}'. Map one under Purchasing › Vendors, "
                  f"or tick 'have it in hand' to sell without ordering.", 'warning')
        else:
            db.session.commit()
            flash('Part added.', 'success')
        return redirect(url_for('service_tickets.view', ticket_id=ticket_id))

    # Manual write-in: not in inventory, no stock movement, no special order.
    stp.part_number = request.form.get('part_number', '').strip()
    cost = request.form.get('cost', '0').strip() or '0'
    stp.description_at_time_of_use = request.form.get('description', '').strip()
    if not stp.part_number:
        flash('Part number is required.', 'danger')
        return redirect(url_for('service_tickets.view', ticket_id=ticket_id))
    try:
        stp.cost_at_time_of_use = float(cost)
    except ValueError:
        flash('Cost must be a number.', 'danger')
        return redirect(url_for('service_tickets.view', ticket_id=ticket_id))

    db.session.add(stp)
    db.session.commit()
    flash('Part added.', 'success')
    return redirect(url_for('service_tickets.view', ticket_id=ticket_id))


@service_tickets_bp.route('/<int:ticket_id>/parts/<int:part_id>/delete', methods=['POST'])
@login_required
@role_required('service_manager', 'technician')
def delete_part(ticket_id, part_id):
    ticket = ServiceTicket.query.filter_by(id=ticket_id, organization_id=g.current_org_id).first_or_404()
    guard = _reject_if_closed(ticket)
    if guard:
        return guard
    part = ServiceTicketPart.query.filter_by(id=part_id, service_ticket_id=ticket.id).first_or_404()
    if part.invoiced:
        flash("Can't remove a part that's already been invoiced.", 'danger')
        return redirect(url_for('service_tickets.view', ticket_id=ticket_id))
    if part.part_inventory_id:
        from app.core.purchasing_service import reverse_part_sale
        reverse_part_sale(part.part, part.quantity, part.po_line_item)
    db.session.delete(part)

    # If this was the last part still on order and the ticket was auto-bumped
    # to "Waiting on Parts" for exactly that reason, revert it rather than
    # leaving a stale status with nothing actually on order anymore - back to
    # whatever it actually was before that bump (Received or In Progress),
    # not always a hardcoded 'In Progress'.
    still_on_order = any(p.id != part.id and p.on_order for p in ticket.parts_used)
    if not still_on_order and ticket.status == 'Waiting on Parts':
        revert_to = 'In Progress'
        last_bump = next(
            (h for h in reversed(_ticket_history(ticket.id))
             if h.changes.get('field') == 'status' and h.changes.get('new') == 'Waiting on Parts'),
            None,
        )
        if last_bump and last_bump.changes.get('old') in ('Received', 'In Progress'):
            revert_to = last_bump.changes['old']
        audit.record_change('ServiceTicket', ticket.id, 'status', ticket.status, revert_to,
                             org_id=g.current_org_id, user_id=current_user.id)
        ticket.status = revert_to

    db.session.commit()
    flash('Part removed.', 'success')
    return redirect(url_for('service_tickets.view', ticket_id=ticket_id))


@service_tickets_bp.route('/<int:ticket_id>/labor/add', methods=['POST'])
@login_required
@role_required('service_manager', 'technician')
def add_labor(ticket_id):
    ticket = ServiceTicket.query.filter_by(id=ticket_id, organization_id=g.current_org_id).first_or_404()
    guard = _reject_if_closed(ticket)
    if guard:
        return guard

    rate_raw = request.form.get('rate', '').strip()
    try:
        hours = float(request.form.get('hours_spent', '0'))
        if rate_raw:
            rate = float(rate_raw)
        else:
            rate = float(current_user.labor_rate or g.current_org.default_labor_rate or 0)
    except (ValueError, TypeError):
        flash('Hours and rate must be numbers.', 'danger')
        return redirect(url_for('service_tickets.view', ticket_id=ticket_id))

    if hours <= 0:
        flash('Hours must be greater than 0.', 'danger')
        return redirect(url_for('service_tickets.view', ticket_id=ticket_id))

    repair_id = request.form.get('repair_id', '').strip()
    db.session.add(ServiceTicketLabor(
        organization_id=g.current_org_id, service_ticket_id=ticket.id, user_id=current_user.id,
        hours_spent=hours, rate_at_time_of_log=rate, description=request.form.get('description', '').strip(),
        repair_id=int(repair_id) if repair_id else None,
    ))
    db.session.commit()
    flash('Labor entry added.', 'success')
    return redirect(url_for('service_tickets.view', ticket_id=ticket_id))


@service_tickets_bp.route('/<int:ticket_id>/labor/<int:labor_id>/delete', methods=['POST'])
@login_required
@role_required('service_manager', 'technician')
def delete_labor(ticket_id, labor_id):
    ticket = ServiceTicket.query.filter_by(id=ticket_id, organization_id=g.current_org_id).first_or_404()
    guard = _reject_if_closed(ticket)
    if guard:
        return guard
    labor = ServiceTicketLabor.query.filter_by(id=labor_id, service_ticket_id=ticket.id).first_or_404()
    if labor.invoiced:
        flash("Can't remove labor that's already been invoiced.", 'danger')
        return redirect(url_for('service_tickets.view', ticket_id=ticket_id))
    db.session.delete(labor)
    db.session.commit()
    flash('Labor entry removed.', 'success')
    return redirect(url_for('service_tickets.view', ticket_id=ticket_id))
