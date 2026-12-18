"""
Billing tasks for the card-up-front trial signup (marketing.start_trial).
Square's own subscription engine bills the recurring $49/mo on its own
(scheduled at signup via billing_service.start_trial_with_card's
start_date) - the one piece it can't do is a one-time charge, so the
$199 setup fee is charged here instead, once the trial actually ends.
"""
from datetime import datetime
from celery import shared_task
from flask import current_app

from app.core.extensions import db
from app.core.billing_service import SETUP_FEE_CENTS


@shared_task
def charge_expired_trial_setup_fees():
    """
    Runs once daily via Celery Beat. Finds card-up-front trial orgs whose
    trial has ended and charges the one-time setup fee exactly once -
    setup_fee_charged_at is both the record of when this happened and the
    idempotency guard, so a retried/overlapping run can't double-charge.
    """
    from app.core.models import Organization
    from app.integrations.square_payments import SquarePaymentService

    now = datetime.utcnow()
    due = Organization.query.filter(
        Organization.subscription_status == 'trial',
        Organization.trial_ends_at.isnot(None),
        Organization.trial_ends_at <= now,
        Organization.card_id.isnot(None),
        Organization.setup_fee_charged_at.is_(None),
    ).all()

    if not due:
        current_app.logger.info("charge_expired_trial_setup_fees: no trials due")
        return {'charged': 0, 'failed': 0}

    square = SquarePaymentService()
    charged, failed = 0, 0

    for org in due:
        try:
            success, result = square.charge_card(
                source_id=org.card_id,
                amount_cents=SETUP_FEE_CENTS,
                customer_id=org.customer_id,
                note=f"Setup Fee for {org.name} (trial ended)",
            )
            if success:
                org.setup_fee_charged_at = now
                db.session.commit()
                charged += 1
                current_app.logger.info(f"charge_expired_trial_setup_fees: org {org.id} charged, payment {result}")
            else:
                failed += 1
                current_app.logger.error(f"charge_expired_trial_setup_fees: org {org.id} failed: {result}")
        except Exception as e:
            db.session.rollback()
            failed += 1
            current_app.logger.error(f"charge_expired_trial_setup_fees: org {org.id} errored: {e}")

    return {'charged': charged, 'failed': failed}
