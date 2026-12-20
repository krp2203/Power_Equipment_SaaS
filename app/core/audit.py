"""Thin helper around the AuditLog model (app/core/models.py) - records a
single field-level change as its own row. AuditLog already existed but had
zero real usage anywhere in the codebase before this."""
from app.core.models import AuditLog
from app.core.extensions import db


def record_change(resource_type, resource_id, field, old_value, new_value, *, org_id, user_id=None):
    """Appends one AuditLog row describing one field changing on one
    resource. Does not commit - the caller commits alongside its own change
    so the audit row and the change it describes land in the same transaction."""
    db.session.add(AuditLog(
        organization_id=org_id,
        user_id=user_id,
        action='UPDATE',
        resource_type=resource_type,
        resource_id=str(resource_id),
        changes={'field': field, 'old': old_value, 'new': new_value},
    ))
