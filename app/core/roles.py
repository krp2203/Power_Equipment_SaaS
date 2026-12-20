"""View-level role gating. Nothing like this existed before this feature -
the one prior precedent, admin_required in app/modules/dealers/routes.py,
is an explicitly documented no-op ("implement role logic later... just
pass through") and is not reused here."""
from functools import wraps
from flask import abort
from flask_login import current_user


def role_required(*allowed_roles):
    """Restrict a view to users whose .role is in allowed_roles.
    'admin' always passes, regardless of allowed_roles."""
    def decorator(f):
        @wraps(f)
        def wrapped(*args, **kwargs):
            if not current_user.is_authenticated:
                abort(401)
            if current_user.role == 'admin' or current_user.role in allowed_roles:
                return f(*args, **kwargs)
            abort(403)
        return wrapped
    return decorator


def can_send_customer_comms(user):
    """True for admin/service_manager always, or for any other user (e.g.
    a technician) an admin has explicitly flagged via User.can_send_customer_comms."""
    return user.role in ('admin', 'service_manager') or bool(getattr(user, 'can_send_customer_comms', False))


def org_has_service_manager(org_id):
    from app.core.models import User
    from app.core.extensions import db
    return db.session.query(
        User.query.filter_by(organization_id=org_id, role='service_manager').exists()
    ).scalar()


def can_manage_tickets(user, org_id):
    """Who can change a ticket's status or reassign its technician.

    Admin/Service Manager always can. A Technician can too, but only when
    the org has no Service Manager at all - small shops where the tech runs
    the whole job solo get full control; once a dealer actually assigns
    someone as Service Manager, status/assignment becomes that person's
    job and technicians go back to working parts/labor/repairs only."""
    if user.role in ('admin', 'service_manager'):
        return True
    if user.role == 'technician':
        return not org_has_service_manager(org_id)
    return False
