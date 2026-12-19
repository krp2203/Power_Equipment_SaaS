"""
Shared billing logic used by both the super-admin "Start Plan" action and
the dealer's own "Start My Plan" action. Trial orgs carry no card on file;
converting to paid always collects a fresh card at the moment of activation.
"""
import calendar
from datetime import date

SETUP_FEE_CENTS = 19900   # $199.00 one-time
DEFAULT_MONTHLY_CENTS = 4900  # $49.00/mo, unless the org has a custom monthly_price

# Per-module add-on pricing, on top of DEFAULT_MONTHLY_CENTS. 'pos' bundles
# Point of Sale + Purchasing + Service Tickets - they share a single
# org.modules flag end to end (require_pos_module guards all three
# blueprints together), so there's one price for all three, not three
# separate ones. 'marketing' and 'ari' are intentionally absent (free
# add-ons for now) - add a line here if that changes. 'facebook' is priced
# even though it's not generally available yet (still in development,
# one-site license only) - compute_monthly_price doesn't know or care
# about availability, only org.modules; the signup flow below is what
# actually keeps facebook off for new trials.
ADDON_MONTHLY_CENTS = {
    'pos': 4900,
    'rental': 2000,
    'facebook': 2000,
}


def compute_monthly_price(modules):
    """The correct monthly_price (cents) for an org given its current
    org.modules dict - base plan plus whichever priced add-ons are on."""
    modules = modules or {}
    return DEFAULT_MONTHLY_CENTS + sum(
        price for key, price in ADDON_MONTHLY_CENTS.items() if modules.get(key)
    )


class ActivationError(Exception):
    """Raised when starting a paid plan fails; message is safe to flash to the user."""
    pass


def _one_month_from_today():
    """YYYY-MM-DD one calendar month out, clamped to the shorter month's last
    day (e.g. Jan 31 -> Feb 28/29). Used as the Square subscription's
    start_date so its first bill lands a month from now, not immediately -
    the one-time charge below already covers month one."""
    today = date.today()
    if today.month == 12:
        year, month = today.year + 1, 1
    else:
        year, month = today.year, today.month + 1
    day = min(today.day, calendar.monthrange(year, month)[1])
    return date(year, month, day).isoformat()


def start_trial_with_card(org, card_nonce, contact_email, contact_name, trial_end_date):
    """
    Starts a card-up-front trial (marketing.start_trial, the public signup
    flow at bentcrankshaft.com): stores the card and schedules a real Square
    subscription to start billing on `trial_end_date`, but charges NOTHING
    today - unlike activate_subscription below, which charges the setup fee
    + first month immediately because it's converting an existing no-card
    trial that's already past the point of needing a nudge.

    Square's own subscription billing engine fires the recurring $49/mo
    automatically on trial_end_date; the one-time $199 setup fee can't ride
    along on a subscription object, so it's charged separately by
    app/tasks/billing.py's daily task once the trial actually ends, using
    the card_id persisted here.

    Raises ActivationError with a user-safe message on any failure.
    Returns nothing; mutates and commits `org` on success.
    """
    from app.core.extensions import db
    from app.integrations.square_payments import SquarePaymentService

    monthly_price_cents = org.monthly_price or DEFAULT_MONTHLY_CENTS

    square = SquarePaymentService()

    customer_id = org.customer_id or square.create_customer(contact_email, contact_name)
    if not customer_id:
        raise ActivationError("Could not create payment customer. Please try again.")

    card_id = square.store_card(customer_id, card_nonce)
    if not card_id:
        raise ActivationError("Could not save the card on file. Please try again.")

    plan_variation_id = square.ensure_base_plan_variation()
    if not plan_variation_id:
        raise ActivationError("Could not set up your subscription plan. Please try again.")

    subscription_id = square.start_subscription(
        customer_id, card_id, plan_variation_id, monthly_price_cents,
        start_date=trial_end_date.strftime('%Y-%m-%d'),
    )
    if not subscription_id:
        raise ActivationError("Could not schedule your subscription. Please try again.")

    org.customer_id = customer_id
    org.card_id = card_id
    org.subscription_id = subscription_id
    org.monthly_price = monthly_price_cents
    # subscription_status stays 'trial' - the webhook (app/modules/api/
    # routes.py's square_webhook) flips it to 'active' on its own once this
    # scheduled subscription actually bills on trial_end_date.
    db.session.commit()


def activate_subscription(org, card_nonce, contact_email, contact_name):
    """
    Converts a trial Organization to an active paid subscription:
    creates the Square customer, charges the setup fee + first month,
    stores the card, ensures the shared Catalog plan exists, and starts a
    real recurring subscription priced at the org's monthly_price.

    Raises ActivationError with a user-safe message on any failure.
    Returns nothing; mutates and commits `org` on success.
    """
    from app.core.extensions import db
    from app.integrations.square_payments import SquarePaymentService

    if org.subscription_status == 'active':
        raise ActivationError("This site's plan is already active.")

    monthly_price_cents = org.monthly_price or DEFAULT_MONTHLY_CENTS
    initial_charge_cents = SETUP_FEE_CENTS + monthly_price_cents

    square = SquarePaymentService()

    customer_id = org.customer_id or square.create_customer(contact_email, contact_name)
    if not customer_id:
        raise ActivationError("Could not create payment customer. Please try again.")

    # The card nonce from the Web Payments SDK is single-use — consume it once
    # here to get a durable card_id, then use that card_id for both the
    # initial charge and the recurring subscription. Charging with the raw
    # nonce and separately trying to store the same (already-spent) nonce
    # produces a card reference Square can't actually bill recurringly.
    card_id = square.store_card(customer_id, card_nonce)
    if not card_id:
        raise ActivationError("Could not save the card on file. Please try again.")

    success, result = square.charge_card(
        source_id=card_id,
        amount_cents=initial_charge_cents,
        customer_id=customer_id,
        note=f"Setup Fee & First Month for {org.name}"
    )
    if not success:
        raise ActivationError(f"Payment failed: {result}")
    payment_id = result

    plan_variation_id = square.ensure_base_plan_variation()
    if not plan_variation_id:
        raise ActivationError(
            f"Card was charged (payment {payment_id}) but the recurring subscription could not be created. "
            "Contact support before retrying to avoid a duplicate charge."
        )

    # start_date one month out: the charge above already covers month one, so
    # the subscription's own first bill should be next cycle, not today too.
    subscription_id = square.start_subscription(
        customer_id, card_id, plan_variation_id, monthly_price_cents,
        start_date=_one_month_from_today(),
    )
    if not subscription_id:
        raise ActivationError(
            f"Card was charged (payment {payment_id}) but the recurring subscription could not be created. "
            "Contact support before retrying to avoid a duplicate charge."
        )

    org.customer_id = customer_id
    org.subscription_id = subscription_id
    org.subscription_status = 'active'
    org.monthly_price = monthly_price_cents
    db.session.commit()

    # Best-effort - covers both call sites (dealer self-service and
    # admin-initiated) since both funnel through here. Must never let a mail
    # hiccup turn an already-successful, already-charged payment into a
    # user-facing error.
    try:
        from app.core.email import send_payment_received_notification
        send_payment_received_notification(
            org, payment_id=payment_id, setup_fee_cents=SETUP_FEE_CENTS,
            monthly_price_cents=monthly_price_cents,
        )
    except Exception as e:
        print(f"Warning: Failed to send payment notification: {e}")
