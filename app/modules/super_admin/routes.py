import os
from flask import render_template, request, flash, redirect, url_for, g, session, current_app, jsonify
from flask_login import login_required, current_user
from werkzeug.security import generate_password_hash
from app.core.extensions import db
from app.core.models import Organization, User
from . import super_admin_bp
from .forms import CreateTenantForm

@super_admin_bp.route('/tenants/add', methods=['GET', 'POST'])
@login_required
def add_tenant():
    # Security: Ensure only Super Admin (Org 1) can do this
    if g.current_org_id != 1 and not session.get('impersonation_origin_org'):
         flash("Unauthorized. Master access required.", "danger")
         return redirect(url_for('marketing.dashboard'))
    
    form = CreateTenantForm()
    
    if form.validate_on_submit():
        import secrets
        import string

        has_dealer_email = bool(form.dealer_email.data)

        # 0. Handle Admin Password. An explicitly-typed password is a
        # deliberate override - always keeps the old behavior (shown in
        # the welcome email + flash). Left blank: if there's an email to
        # send to, the dealer sets their own password via a one-time
        # setup link instead (see below) - raw_password then becomes a
        # throwaway value, never shown anywhere, only needed to satisfy
        # User.password's NOT NULL column. Only when there's no email at
        # all (nowhere to send a link) do we fall back to a real
        # auto-generated temp password surfaced in the flash, so the
        # admin can still relay it manually.
        raw_password = form.admin_password.data
        was_auto_gen = False
        use_setup_link = False
        if not raw_password:
            was_auto_gen = True
            if has_dealer_email:
                use_setup_link = True
                raw_password = secrets.token_urlsafe(24)
            else:
                alphabet = string.ascii_letters + string.digits
                raw_password = ''.join(secrets.choice(alphabet) for _ in range(12))

        # 1. Create Organization
        from datetime import datetime, timedelta

        new_org = Organization(
            name=form.org_name.data,
            slug=form.slug.data.lower(), # Enforce lowercase for subdomains
            custom_domain=form.custom_domain.data.lower() if form.custom_domain.data else None,
            settings={},
            # New dealers start as a plain marketing site; the Point of Sale
            # system is switched on per dealer from the Site Manager below.
            modules={'ari': False, 'facebook': False, 'marketing': False, 'pos': False, 'rental': False},
            theme_config={'primaryColor': '#2563EB', 'logo_url': None}, # Default Blue

            # Manually-created dealers also start on a free trial, same as
            # public self-service signups; convert via Site Manager's "Start Plan".
            subscription_status='trial',
            trial_ends_at=datetime.utcnow() + timedelta(days=10)
        )
        db.session.add(new_org)
        db.session.flush() # Get ID
        
        # 2. Create Admin User for that Org
        new_user = User(
            username=form.admin_username.data,
            email=form.dealer_email.data or None,
            password=generate_password_hash(raw_password),
            organization_id=new_org.id,
            password_reset_required=True # ALWAYS force change on first login for new sites
            # role='admin' # If/When we have role field
        )
        db.session.add(new_user)
        db.session.commit()

        # 3. Send Dealer Welcome Email (only if an email was provided)
        if has_dealer_email:
            try:
                from app.core.email import send_welcome_email
                setup_url = None
                if use_setup_link:
                    from itsdangerous import URLSafeTimedSerializer
                    s = URLSafeTimedSerializer(current_app.config['SECRET_KEY'], salt='dealer-setup')
                    token = s.dumps({'user_id': new_user.id, 'v': new_user.setup_token_version})
                    # Built from the new org's own subdomain (public_base_url),
                    # not url_for(..., _external=True) - the SaaS Admin is
                    # browsing the bare master domain right now, which is
                    # exactly the bug fixed for the password-reset links.
                    setup_url = f"{new_org.public_base_url}/auth/setup-account/{token}"
                send_welcome_email(
                    dealer_name=new_org.name,
                    dealer_email=form.dealer_email.data,
                    username=new_user.username,
                    dealer_slug=new_org.slug,
                    temp_password=None if use_setup_link else raw_password,
                    setup_url=setup_url,
                    custom_domain=new_org.custom_domain
                )
            except Exception as e:
                print(f"Warning: Failed to send welcome email: {e}")

        # 4. Send Admin Notification Email
        try:
            from app.core.email import send_dealer_admin_notification
            send_dealer_admin_notification(
                dealer_name=new_org.name,
                dealer_slug=new_org.slug,
                custom_domain=new_org.custom_domain
            )
        except Exception as e:
            print(f"Warning: Failed to send admin notification: {e}")

        msg = f"Site '{new_org.name}' created successfully!"
        if use_setup_link:
            msg += " A setup email was sent so the dealer can create their own password."
        elif was_auto_gen:
            msg += f" TEMP CREDENTIALS -> User: {new_user.username} | Pass: {raw_password}"

        flash(msg, "success")
        return redirect(url_for('super_admin.add_tenant'))
        
    return render_template('super_admin/add.html', form=form)

@super_admin_bp.route('/tenants/<int:org_id>/start-plan', methods=['GET', 'POST'])
@login_required
def start_plan(org_id):
    # Security: Ensure only Super Admin (Org 1) can do this
    if g.current_org_id != 1 and not session.get('impersonation_origin_org'):
        flash("Unauthorized. Master access required.", "danger")
        return redirect(url_for('marketing.dashboard'))

    org = Organization.query.get_or_404(org_id)
    admin_user = User.query.filter_by(organization_id=org.id, role='admin').first()

    if request.method == 'POST':
        from app.core.billing_service import activate_subscription, ActivationError
        card_nonce = request.form.get('card_nonce')
        try:
            activate_subscription(
                org,
                card_nonce=card_nonce,
                contact_email=(admin_user.email if admin_user else None) or 'billing@bentcrankshaft.com',
                contact_name=org.name
            )
            flash(f"'{org.name}' is now on an active paid plan.", "success")
        except ActivationError as e:
            flash(str(e), "danger")
        return redirect(url_for('marketing.dashboard'))

    return render_template(
        'super_admin/start_plan.html',
        org=org,
        SQUARE_ENVIRONMENT=os.environ.get('SQUARE_ENVIRONMENT', 'sandbox'),
        SQUARE_APP_ID=os.environ.get('SQUARE_APP_ID'),
        SQUARE_LOCATION_ID=os.environ.get('SQUARE_LOCATION_ID'),
        start_plan_action_url=url_for('super_admin.start_plan', org_id=org.id)
    )

@super_admin_bp.route('/tenants', methods=['GET'])
@login_required
def list_tenants():
    # Deprecated: Redirect content to SaaS Dashboard
    return redirect(url_for('marketing.dashboard'))

@super_admin_bp.route('/tenants/<int:org_id>/impersonate')
@login_required
def impersonate(org_id):
    # Security: Ensure only Super Admin (Org 1) can do this
    if g.current_org_id != 1 and not session.get('impersonation_origin_org'):
         flash("Unauthorized.", "danger")
         return redirect(url_for('main.index'))

    target_org = Organization.query.get_or_404(org_id)
    
    # Store original org if this is the first hop
    if 'impersonation_origin_org' not in session:
        session['impersonation_origin_org'] = g.current_org_id
        
    # Switch Context
    session['organization_id'] = target_org.id
    
    flash(f"Now viewing as {target_org.name}", "warning")
    return redirect(url_for('marketing.dashboard'))

@super_admin_bp.route('/impersonate/exit')
@login_required
def exit_impersonation():
    origin_id = session.get('impersonation_origin_org')
    if origin_id:
        session['organization_id'] = origin_id
        session.pop('impersonation_origin_org', None)
        flash("Restored original admin context.", "info")
    else:
        flash("No active impersonation session.", "secondary")
        
    return redirect(url_for('marketing.dashboard'))

@super_admin_bp.route('/tenants/<int:org_id>/toggle-active', methods=['POST'])
@login_required
def toggle_active(org_id):
    # Security: Ensure only Super Admin (Org 1) can do this
    if g.current_org_id != 1 and not session.get('impersonation_origin_org'):
         flash("Unauthorized.", "danger")
         return redirect(url_for('main.index'))

    # Prevent deactivating Org 1
    if org_id == 1:
        flash("Cannot deactivate master organization.", "danger")
        return redirect(url_for('marketing.dashboard'))

    org = Organization.query.get_or_404(org_id)
    org.is_active = not org.is_active
    db.session.commit()
    
    status_msg = "activated" if org.is_active else "deactivated"
    flash(f"Organization '{org.name}' has been {status_msg}.", "success")
    
    return redirect(url_for('marketing.dashboard'))

@super_admin_bp.route('/tenants/<int:org_id>/delete', methods=['POST'])
@login_required
def delete_tenant(org_id):
    # Security: Ensure only Super Admin (Org 1) can do this
    if g.current_org_id != 1 and not session.get('impersonation_origin_org'):
         flash("Unauthorized.", "danger")
         return redirect(url_for('main.index'))

    # Prevent deleting Org 1
    if org_id == 1:
        flash("Cannot delete master organization.", "danger")
        return redirect(url_for('marketing.dashboard'))

    org = Organization.query.get_or_404(org_id)
    
    # Safety: Only allow deletion if organization is already inactive
    if org.is_active:
        flash(f"Cannot delete active organization. Please deactivate '{org.name}' first.", "warning")
        return redirect(url_for('marketing.dashboard'))
    
    org_name = org.name
    
    # Delete organization (cascade will handle related records via SQLAlchemy relationships)
    db.session.delete(org)
    db.session.commit()
    
    flash(f"Organization '{org_name}' has been permanently deleted.", "success")
    return redirect(url_for('marketing.dashboard'))

@super_admin_bp.route('/tenants/<int:org_id>/reset-resend', methods=['POST'])
@login_required
def reset_and_resend(org_id):
    """For a dealer who lost/never got their setup email, or needs a fresh
    credential: forces a new password (never shown anywhere - the dealer
    sets their own via the emailed link, same as add_tenant's setup-link
    path), resends the welcome email with a new one-time setup link, and
    replays the onboarding walkthrough on next login. Touches nothing
    else - onboarding_complete is a pure gate/redirect flag
    (settings.onboarding / marketing.dashboard), not a data reset.
    """
    # Security: Ensure only Super Admin (Org 1) can do this
    if g.current_org_id != 1 and not session.get('impersonation_origin_org'):
         flash("Unauthorized.", "danger")
         return redirect(url_for('main.index'))

    # Prevent resetting Org 1's own account this way
    if org_id == 1:
        flash("Cannot reset the master organization's account this way.", "danger")
        return redirect(url_for('marketing.dashboard'))

    org = Organization.query.get_or_404(org_id)

    # add_tenant doesn't actually set role='admin' on the user it creates
    # (see the commented-out line there), so a strict role='admin' lookup
    # would miss most dealers created that way - fall back to simply the
    # org's first/oldest user.
    admin_user = (
        User.query.filter_by(organization_id=org.id, role='admin').first()
        or User.query.filter_by(organization_id=org.id).order_by(User.id).first()
    )
    if not admin_user:
        flash(f"'{org.name}' has no users to send a setup link to.", "danger")
        return redirect(url_for('marketing.dashboard'))
    if not admin_user.email:
        flash(f"{admin_user.username} doesn't have an email address on file - can't send a setup link.", "danger")
        return redirect(url_for('marketing.dashboard'))

    import secrets
    raw_password = secrets.token_urlsafe(24)  # throwaway - never shown anywhere
    admin_user.password = generate_password_hash(raw_password)
    admin_user.password_reset_required = True
    # Bumping this invalidates any older setup link already sent to this
    # user (used or not) - see the version check in auth.setup_account_token.
    admin_user.setup_token_version += 1
    org.onboarding_complete = False
    db.session.commit()

    from itsdangerous import URLSafeTimedSerializer
    s = URLSafeTimedSerializer(current_app.config['SECRET_KEY'], salt='dealer-setup')
    token = s.dumps({'user_id': admin_user.id, 'v': admin_user.setup_token_version})
    setup_url = f"{org.public_base_url}/auth/setup-account/{token}"

    from app.core.email import send_welcome_email
    if send_welcome_email(
        dealer_name=org.name,
        dealer_email=admin_user.email,
        username=admin_user.username,
        dealer_slug=org.slug,
        temp_password=None,
        setup_url=setup_url,
        custom_domain=org.custom_domain,
        is_resend=True
    ):
        flash(f"A new setup link was sent to {admin_user.email}. {org.name}'s setup walkthrough will show again on next login.", "success")
    else:
        flash("Couldn't send the setup email - check mail settings and try again.", "danger")

    return redirect(url_for('marketing.dashboard'))

@super_admin_bp.route('/users/<int:user_id>/reset-password', methods=['POST'])
@login_required
def reset_user_password(user_id):
    # Security: Ensure only Super Admin (Org 1) can do this
    if g.current_org_id != 1 and not session.get('impersonation_origin_org'):
         flash("Unauthorized.", "danger")
         return redirect(url_for('main.index'))

    user = User.query.get_or_404(user_id)

    # Same email-link mechanism as the dealer-admin reset
    # (settings.send_user_password_reset) rather than generating a temp
    # password to relay by hand - that meant the SaaS admin had to email or
    # message the plaintext temp password to the site admin themselves,
    # which is exactly the insecure channel this flow replaces. The user's
    # existing password stays valid until they actually click the link and
    # set a new one (consistent with the dealer-admin flow), rather than
    # being invalidated immediately.
    if not user.email:
        flash(f"{user.username} doesn't have an email address on file - can't send a reset link.", "danger")
        return redirect(url_for('marketing.dashboard'))

    from itsdangerous import URLSafeTimedSerializer
    s = URLSafeTimedSerializer(current_app.config['SECRET_KEY'], salt='password-reset')
    token = s.dumps({'user_id': user.id})
    # Build the link from the TARGET user's own org, not _external=True
    # (which would resolve to whatever host the SaaS admin is currently
    # browsing - the bare master domain here, not the dealer's own site).
    # Clicking a link on the wrong host, setting the password, and logging
    # in all worked, but the next request's session (org X) vs. host
    # (master org) mismatch correctly triggered this app's own tenant
    # security check and silently logged the user back out - looked like
    # "goes back to the master site" but was really a signal the link was
    # never pointing at the right place to begin with.
    base_url = user.organization.public_base_url if user.organization else "https://bentcrankshaft.com"
    reset_url = f"{base_url}/auth/reset-password/{token}"

    from app.core.email import send_password_reset_email
    org_name = user.organization.name if user.organization else None
    if send_password_reset_email(user, reset_url, org_name=org_name):
        flash(f"Password reset email sent to {user.username} ({user.email}).", "success")
    else:
        flash("Couldn't send the reset email - check mail settings and try again.", "danger")

    return redirect(url_for('marketing.dashboard'))

@super_admin_bp.route('/tenants/<int:org_id>/update-modules', methods=['POST'])
@login_required
def update_modules(org_id):
    # Security: Ensure only Super Admin (Org 1) can do this
    if g.current_org_id != 1 and not session.get('impersonation_origin_org'):
         return jsonify({"error": "Unauthorized"}), 403

    org = Organization.query.get_or_404(org_id)
    
    # Update modules based on form checkboxes
    # Use a copy to avoid mutation detection issues and reference sharing
    current_modules = dict(org.modules or {})
    
    # Track changes for logging
    changes = []
    
    # We expect these switches to be in the form if they are present in the row
    # Checkbox logic: Presence in form = True, Absence = False
    for key in ['pos', 'marketing', 'facebook', 'ari', 'rental']:
        new_val = key in request.form
        if current_modules.get(key) != new_val:
            changes.append(f"{key}: {current_modules.get(key)} -> {new_val}")
            current_modules[key] = new_val

    # facebook posting only happens from the marketing/media page - it has no
    # standalone destination, so it can't be on while marketing is off.
    if current_modules.get('facebook') and not current_modules.get('marketing'):
        current_modules['facebook'] = False
        changes.append("facebook: forced off (marketing is off, so Facebook has no page to post from)")

    current_app.logger.info(f"Form data for Org {org_id}: {request.form}")

    if changes:
        current_app.logger.info(f"Updating modules for Org {org_id}: {', '.join(changes)}")
        org.modules = current_modules

        from app.core.billing_service import compute_monthly_price
        new_price = compute_monthly_price(current_modules)
        price_synced = True
        if org.subscription_id:
            from app.integrations.square_payments import SquarePaymentService
            price_synced = SquarePaymentService().update_subscription_price(org.subscription_id, new_price)
        # Only move monthly_price if Square actually confirmed the new price
        # (or there's no live subscription to diverge from) - otherwise our
        # DB would say one price while the dealer's real subscription still
        # bills the old one, with nothing telling staff to follow up.
        if price_synced:
            org.monthly_price = new_price

        # Force SQLAlchemy to see the change in the JSON field
        from sqlalchemy.orm.attributes import flag_modified
        flag_modified(org, "modules")

        db.session.commit()
        if price_synced:
            flash(f"Modules updated for {org.name}.", "success")
        else:
            current_app.logger.warning(f"Org {org_id}: modules updated but Square subscription price push failed - monthly_price left at ${org.monthly_price/100:.2f}, Square subscription {org.subscription_id} still bills the old amount.")
            flash(f"Modules updated for {org.name}, but the price change could not be pushed to Square - their subscription still bills the old amount (${org.monthly_price/100:.2f}/mo). Try again or contact support.", "warning")
    else:
        # If no changes were detected, it might be because the form was submitted 
        # but nothing was toggled. We still flash to show we processed it.
        flash(f"Checked modules for {org.name} - no changes needed.", "info")
    
    return redirect(url_for('marketing.dashboard'))

@super_admin_bp.route('/tenants/<int:org_id>/update-modules-ajax', methods=['POST'])
@login_required
def update_modules_ajax(org_id):
    # Security: Ensure only Super Admin (Org 1) can do this
    if g.current_org_id != 1 and not session.get('impersonation_origin_org'):
         return jsonify({"success": False, "error": "Unauthorized"}), 403

    org = Organization.query.get_or_404(org_id)
    data = request.get_json()
    
    module_key = data.get('module')
    is_enabled = data.get('enabled')
    
    if not module_key:
        return jsonify({"success": False, "error": "Module key missing"}), 400
        
    modules = org.modules
    if not isinstance(modules, dict):
        modules = {}
        
    modules[module_key] = is_enabled

    # Same invariant as the form-based update-modules route: Facebook posting
    # only happens from the marketing/media page, so it can't be on without it.
    if modules.get('facebook') and not modules.get('marketing'):
        modules['facebook'] = False

    org.modules = modules

    from app.core.billing_service import compute_monthly_price
    new_price = compute_monthly_price(modules)
    price_synced = True
    if org.subscription_id:
        from app.integrations.square_payments import SquarePaymentService
        price_synced = SquarePaymentService().update_subscription_price(org.subscription_id, new_price)
    # Only move monthly_price if Square actually confirmed the new price (or
    # there's no live subscription to diverge from) - see update_modules
    # above for why: otherwise our DB and the dealer's real subscription
    # would silently disagree on price.
    if price_synced:
        org.monthly_price = new_price

    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(org, "modules")

    db.session.commit()

    if not price_synced:
        current_app.logger.warning(f"Org {org_id}: modules updated but Square subscription price push failed - monthly_price left at ${org.monthly_price/100:.2f}, Square subscription {org.subscription_id} still bills the old amount.")
        return jsonify({
            "success": True,
            "price_synced": False,
            "warning": f"Modules updated, but the price change could not be pushed to Square - the subscription still bills ${org.monthly_price/100:.2f}/mo. Try again or contact support.",
        })

    return jsonify({"success": True, "price_synced": True})

@super_admin_bp.route('/tenants/<int:org_id>/update-price', methods=['POST'])
@login_required
def update_price(org_id):
    # Security: Ensure only Super Admin (Org 1) can do this
    if g.current_org_id != 1 and not session.get('impersonation_origin_org'):
        flash("Unauthorized.", "danger")
        return redirect(url_for('main.index'))

    org = Organization.query.get_or_404(org_id)

    try:
        new_price_dollars = float(request.form.get('monthly_price_dollars', ''))
        new_price_cents = round(new_price_dollars * 100)
        if new_price_cents < 0:
            raise ValueError()
    except (TypeError, ValueError):
        flash("Invalid price.", "danger")
        return redirect(url_for('marketing.dashboard'))

    org.monthly_price = new_price_cents

    if org.subscription_status == 'active' and org.subscription_id:
        from app.integrations.square_payments import SquarePaymentService
        square = SquarePaymentService()
        if not square.update_subscription_price(org.subscription_id, new_price_cents):
            flash(f"Price saved locally, but updating the live Square subscription for '{org.name}' failed. Contact support.", "warning")
            db.session.commit()
            return redirect(url_for('marketing.dashboard'))

    db.session.commit()
    flash(f"'{org.name}' monthly price set to ${new_price_dollars:.2f}.", "success")
    return redirect(url_for('marketing.dashboard'))


@super_admin_bp.route('/tenants/<int:org_id>/update-custom-domain', methods=['POST'])
@login_required
def update_custom_domain(org_id):
    """
    Sites are created with just a subdomain; a custom domain typically gets
    added later (e.g. once a trial converts to paid) - this is the only
    place to do that outside of impersonating the dealer and hunting
    through their own Settings page. Re-sends the same setup-checklist
    email add_tenant() sends at creation (SSL cert, nginx config, DNS)
    whenever the domain is actually set/changed, since that only ever fired
    once before - at creation - and was silently lost for every dealer
    who added a domain afterward instead of at signup.
    """
    if g.current_org_id != 1 and not session.get('impersonation_origin_org'):
        flash("Unauthorized. Master access required.", "danger")
        return redirect(url_for('main.index'))

    org = Organization.query.get_or_404(org_id)
    old_domain = org.custom_domain
    new_domain = (request.form.get('custom_domain') or '').strip().lower() or None

    org.custom_domain = new_domain
    db.session.commit()

    if new_domain and new_domain != old_domain:
        try:
            from app.core.email import send_dealer_admin_notification
            send_dealer_admin_notification(
                dealer_name=org.name,
                dealer_slug=org.slug,
                custom_domain=new_domain
            )
            flash(f"Custom domain for '{org.name}' set to '{new_domain}'. Setup checklist emailed to you.", "success")
        except Exception as e:
            flash(f"Custom domain saved, but the setup-checklist email failed to send: {e}", "warning")
    elif new_domain:
        flash(f"Custom domain for '{org.name}' updated.", "success")
    else:
        flash(f"Custom domain removed for '{org.name}'.", "success")

    return redirect(url_for('marketing.dashboard'))


@super_admin_bp.route('/tenants/bulk-raise-price', methods=['POST'])
@login_required
def bulk_raise_price():
    # Security: Ensure only Super Admin (Org 1) can do this
    if g.current_org_id != 1 and not session.get('impersonation_origin_org'):
        flash("Unauthorized.", "danger")
        return redirect(url_for('main.index'))

    try:
        raise_by_dollars = float(request.form.get('raise_by_dollars', ''))
        raise_by_cents = round(raise_by_dollars * 100)
        if raise_by_cents <= 0:
            raise ValueError()
    except (TypeError, ValueError):
        flash("Invalid raise amount.", "danger")
        return redirect(url_for('marketing.dashboard'))

    include_org_ids = {int(v) for v in request.form.getlist('include_org_id')}
    orgs = Organization.query.filter(
        Organization.id != 1,
        Organization.subscription_status == 'active',
        Organization.id.in_(include_org_ids)
    ).all() if include_org_ids else []

    if not orgs:
        flash("No active dealers were selected to raise.", "warning")
        return redirect(url_for('marketing.dashboard'))

    from app.integrations.square_payments import SquarePaymentService
    square = SquarePaymentService()
    updated, failed = [], []

    for org in orgs:
        new_price = (org.monthly_price or 4900) + raise_by_cents
        if org.subscription_id and not square.update_subscription_price(org.subscription_id, new_price):
            failed.append(org.name)
            continue
        org.monthly_price = new_price
        updated.append(org.name)

    db.session.commit()

    if updated:
        flash(f"Raised price by ${raise_by_dollars:.2f}/mo for: {', '.join(updated)}.", "success")
    if failed:
        flash(f"Failed to update live Square subscription for: {', '.join(failed)} (local price unchanged for these).", "danger")
    return redirect(url_for('marketing.dashboard'))

@super_admin_bp.route('/tenants/<int:org_id>/toggle-exempt', methods=['POST'])
@login_required
def toggle_exempt(org_id):
    # Security: Ensure only Super Admin (Org 1) can do this
    if g.current_org_id != 1 and not session.get('impersonation_origin_org'):
        flash("Unauthorized.", "danger")
        return redirect(url_for('main.index'))

    if org_id == 1:
        flash("Not applicable to the master organization.", "danger")
        return redirect(url_for('marketing.dashboard'))

    org = Organization.query.get_or_404(org_id)

    if org.subscription_status == 'exempt':
        from datetime import datetime, timedelta
        org.subscription_status = 'trial'
        org.trial_ends_at = datetime.utcnow() + timedelta(days=10)
        flash(f"'{org.name}' is no longer exempt from billing — they're back on a fresh 10-day trial.", "success")
    elif org.subscription_status == 'active':
        flash(f"'{org.name}' already has an active paid plan; remove/cancel that first.", "danger")
        return redirect(url_for('marketing.dashboard'))
    else:
        org.subscription_status = 'exempt'
        flash(f"'{org.name}' is now exempt from billing. Use 'Start Plan' any time to begin charging them.", "success")

    db.session.commit()
    return redirect(url_for('marketing.dashboard'))
