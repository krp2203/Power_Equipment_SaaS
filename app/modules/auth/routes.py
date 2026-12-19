import os
from flask import render_template, redirect, url_for, flash, request, session, g, abort
from flask_login import login_user, logout_user, login_required, current_user
from werkzeug.security import check_password_hash, generate_password_hash
from app.core.models import User, Organization
from app.core.extensions import db
from app.core.multitenancy import global_tenant_bypass
from . import auth_bp
from .forms import ProfileForm, ChangePasswordForm, LoginForm, SetNewPasswordForm

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        # Instead of auto-redirecting (which traps users in the wrong tenant context),
        # show them a choice: Continue or Logout.
        return render_template('auth/already_logged_in.html')
    
    form = LoginForm()
    
    if form.validate_on_submit():
        print("DEBUG: Login POST received")
        username = form.username.data.strip() if form.username.data else ""
        password = form.password.data
        print(f"DEBUG: Attempting to login user: '{username}'")
        
        # 1. Find User (Try exact match, then try lowercase fallback)
        users = User.query.filter_by(username=username).all()
        if not users and username:
             # Try lowercase match just in case
             users = User.query.filter_by(username=username.lower()).all()

        user_to_login = None
        
        for user in users:
            if user.password and check_password_hash(user.password, password):
                user_to_login = user
                break
            else:
                print(f"DEBUG: Password check failed for user ID {user.id} in Org {user.organization_id}")
        
        if user_to_login:
            print("DEBUG: User found and password verified.")
            # 2. Login User
            try:
                login_user(user_to_login)
                print("DEBUG: login_user successful")
            except Exception as e:
                print(f"ERROR in login_user: {e}")
                raise e
            
            # 3. Set Tenant Context
            session['organization_id'] = user_to_login.organization_id
            print(f"DEBUG: Session Org ID set to {user_to_login.organization_id}")
            
            # 4. Check for mandatory password reset
            if user_to_login.password_reset_required:
                flash('Welcome! Please set a permanent password for your new account.', 'warning')
                return redirect(url_for('auth.force_reset'))
            
            next_page = request.args.get('next')
            return redirect(next_page or url_for('marketing.dashboard'))
        else:
            flash('Invalid username or password.', 'danger')

    return render_template('auth/login.html', form=form)

@auth_bp.route('/logout')
def logout():
    try:
        print("DEBUG: Logout Route Hit")
        print(f"DEBUG: Current User before logout: {current_user}")
        
        logout_user()
        
        # Explicitly clear all relevant session data
        session.clear() 
        
        print("DEBUG: Session cleared and user logged out.")
        
        response = redirect(url_for('auth.login'))
        
        # Force delete cookies for all possible domains
        response.delete_cookie('pes_session_v2', domain='.bentcrankshaft.com', path='/')
        response.delete_cookie('pes_session_v2', path='/')
        
        flash('You have been logged out.', 'info')
        return response
    except Exception as e:
        print(f"ERROR in logout: {e}")
        return str(e), 500

# Temporary route to verify auth works
@auth_bp.route('/')
@login_required
def index():
    return render_template('auth/dashboard_stub.html')

@auth_bp.route('/force-reset', methods=['GET', 'POST'])
@login_required
def force_reset():
    """Route for users who MUST change their password before proceeding."""
    if not current_user.password_reset_required:
        return redirect(url_for('marketing.dashboard'))
        
    form = ChangePasswordForm()
    # Profile update part not needed here, only password
    if form.validate_on_submit():
        if check_password_hash(current_user.password, form.current_password.data):
            current_user.password = generate_password_hash(form.new_password.data)
            current_user.password_reset_required = False
            db.session.commit()
            flash('Your password has been set. Welcome to your dashboard!', 'success')
            return redirect(url_for('marketing.dashboard'))
        else:
            flash('Incorrect current password.', 'danger')
            
    return render_template('auth/force_reset.html', form=form)

@auth_bp.route('/reset-password/<token>', methods=['GET', 'POST'])
def reset_password_token(token):
    """Public landing page for a password-reset link (emailed by an admin
    from Settings > Users, or a future self-service 'forgot password' flow).
    No login required - the signed, time-limited token IS the authorization,
    unlike force_reset above which requires an active session plus knowing
    the current/temp password."""
    from itsdangerous import URLSafeTimedSerializer, SignatureExpired, BadData
    from flask import current_app

    s = URLSafeTimedSerializer(current_app.config['SECRET_KEY'], salt='password-reset')
    try:
        data = s.loads(token, max_age=86400)  # 24 hours
        # The verified signature IS the authorization for this lookup, so it
        # must not also be silently org-scoped by the global multitenancy
        # filter (app/core/multitenancy.py) - an anonymous visitor clicking
        # this link has no session, so g.current_org_id falls back to the
        # master org (1) and g.is_superuser is False, meaning the filter
        # would inject organization_id == 1 onto this query and return None
        # for any user outside org 1, even though the token is 100% valid.
        # This exact bug: a SaaS Admin resetting a user at a dealer other
        # than org 1, from the bare bentcrankshaft.com domain, always failed
        # with "invalid" - the token decoded and verified fine, the lookup
        # right after it just silently returned nothing.
        with global_tenant_bypass():
            reset_user = User.query.get(data.get('user_id'))
    except SignatureExpired:
        # e.payload here is the raw base64-encoded bytes, not a decoded dict
        # (confirmed directly against itsdangerous - do not call .get() on
        # it) - logging the token prefix is simple and safe, and already
        # distinguishes "expired" from the BadData case below, which is the
        # diagnostic distinction that actually matters.
        current_app.logger.warning(f"Password reset link expired: token prefix {token[:12]!r}")
        flash('This password reset link has expired. Please ask an administrator to send a new one.', 'danger')
        return redirect(url_for('auth.login'))
    except BadData as e:
        # Signature/format check failed outright - no trustworthy payload to
        # read. Logging a short prefix (not the full token) and the
        # exception's own class name is enough to tell a corrupted-in-transit
        # token (e.g. an email client/gateway mangling the link) apart from
        # one that's simply garbage, without logging a sensitive value
        # indefinitely.
        current_app.logger.warning(
            f"Password reset link rejected ({type(e).__name__}): token prefix {token[:12]!r}"
        )
        flash('This password reset link is invalid.', 'danger')
        return redirect(url_for('auth.login'))

    if not reset_user:
        flash('This password reset link is invalid.', 'danger')
        return redirect(url_for('auth.login'))

    form = SetNewPasswordForm()
    if form.validate_on_submit():
        reset_user.password = generate_password_hash(form.new_password.data)
        reset_user.password_reset_required = False
        db.session.commit()
        flash('Your password has been reset. You can now log in.', 'success')
        return redirect(url_for('auth.login'))

    return render_template('auth/reset_password.html', form=form, reset_user=reset_user)

@auth_bp.route('/setup-account/<token>', methods=['GET', 'POST'])
def setup_account_token(token):
    """First-time password setup for a dealer account created by the SaaS
    Admin (super_admin.add_tenant) with an email on file. Deliberately a
    separate route/salt from reset_password_token above rather than a
    shared one: that flow expires after 24h and is reusable until then,
    while this one must never expire on a timer but must only work once -
    opposite tradeoffs, so overloading one route for both risked breaking
    the already-shipped reset flow.
    """
    from itsdangerous import URLSafeTimedSerializer, BadData
    from flask import current_app

    s = URLSafeTimedSerializer(current_app.config['SECRET_KEY'], salt='dealer-setup')
    try:
        # No max_age - this link is meant to sit in an inbox indefinitely
        # until the dealer gets to it, unlike the reset-password link.
        data = s.loads(token)
        # Same cross-tenant lookup consideration as reset_password_token:
        # an anonymous visitor has no session, so the global multitenancy
        # filter would otherwise scope this query to the master org and
        # silently return nothing for any other dealer's user.
        with global_tenant_bypass():
            setup_user = User.query.get(data.get('user_id'))
    except BadData as e:
        current_app.logger.warning(
            f"Dealer setup link rejected ({type(e).__name__}): token prefix {token[:12]!r}"
        )
        flash('This setup link is invalid.', 'danger')
        return redirect(url_for('auth.login'))

    if not setup_user:
        flash('This setup link is invalid.', 'danger')
        return redirect(url_for('auth.login'))

    # Version check: a "Reset & Resend" admin action (super_admin routes)
    # bumps setup_token_version and mints a fresh token whenever it needs
    # to issue a new link for this account - this is what makes an older
    # link (already used, or just superseded by a newer one) stop working,
    # since the version embedded in an old token can never match a bumped
    # counter. `.get('v', 0)` makes a token minted before this version
    # check existed (no 'v' key at all) compare equal to a freshly
    # migrated user's default of 0, so nothing already in flight breaks.
    if data.get('v', 0) != setup_user.setup_token_version:
        flash('This setup link is no longer valid - a newer one may have been sent. Contact support if you need the latest link.', 'danger')
        return redirect(url_for('auth.login'))

    # Single-use, enforced via the same flag that makes the account need
    # setup in the first place: it starts True at account creation and
    # flips False the moment a password is successfully set below, so a
    # second visit to this same link (forwarded, bookmarked, reused) lands
    # here instead of being allowed to silently overwrite the password
    # again.
    if not setup_user.password_reset_required:
        flash('This setup link has already been used. Contact support if you need a new one.', 'danger')
        return redirect(url_for('auth.login'))

    form = SetNewPasswordForm()
    if form.validate_on_submit():
        # The check above (plain Python, against a row fetched earlier in
        # the request) isn't atomic against two genuinely simultaneous
        # submissions of the same link - both could pass it before either
        # commits. Re-fetch with a row lock and the same condition built
        # into the WHERE clause, so only one concurrent request can ever
        # win this; a loser sees locked_user as None and is rejected here
        # instead of silently overwriting the first submission's password.
        with global_tenant_bypass():
            locked_user = (
                User.query.filter_by(id=setup_user.id, password_reset_required=True)
                .with_for_update()
                .first()
            )
        if not locked_user:
            flash('This setup link has already been used. Contact support if you need a new one.', 'danger')
            return redirect(url_for('auth.login'))
        setup_user = locked_user

        setup_user.password = generate_password_hash(form.new_password.data)
        # Not bumping setup_token_version here - password_reset_required
        # alone already makes this exact token single-use (the check
        # above), and leaving the version unchanged means a stray re-visit
        # of this same, just-used link correctly says "already been
        # used" instead of the less specific "no longer valid" (which is
        # reserved for when a newer link has actually superseded this one).
        setup_user.password_reset_required = False
        db.session.commit()
        flash('Your password has been set. You can now log in.', 'success')
        return redirect(url_for('auth.login'))

    return render_template('auth/reset_password.html', form=form, reset_user=setup_user)

@auth_bp.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    profile_form = ProfileForm()
    password_form = ChangePasswordForm()
    
    # Handle Profile Update
    if profile_form.submit_profile.data and profile_form.validate():
        current_user.first_name = profile_form.first_name.data
        current_user.last_name = profile_form.last_name.data
        current_user.email = profile_form.email.data
        db.session.commit()
        flash('Profile details updated.', 'success')
        return redirect(url_for('auth.profile'))
        
    # Handle Password Change
    if password_form.submit_password.data and password_form.validate():
        if check_password_hash(current_user.password, password_form.current_password.data):
            current_user.password = generate_password_hash(password_form.new_password.data)
            db.session.commit()
            flash('Password changed successfully.', 'success')
            return redirect(url_for('auth.profile'))
        else:
            flash('Incorrect current password.', 'danger')
            
    # Pre-populate Profile Form
    if request.method == 'GET':
        profile_form.first_name.data = current_user.first_name
        profile_form.last_name.data = current_user.last_name
        profile_form.email.data = current_user.email

    return render_template('auth/profile.html', profile_form=profile_form, password_form=password_form)

from .forms import SignupForm

@auth_bp.route('/signup', methods=['GET', 'POST'])
def signup():
    # Self-serve org creation only makes sense from the main marketing
    # domain - reachable from any dealer's own subdomain/custom domain, or
    # an unmapped host like a stray test subdomain, it's just a target for
    # bots/crawlers to spin up junk trial orgs (see app/__init__.py's
    # g.is_main_domain, deliberately narrower than the "unmapped domain
    # defaults to Master org" fallback used elsewhere).
    if not g.get('is_main_domain'):
        abort(404)

    if current_user.is_authenticated:
        return redirect(url_for('marketing.dashboard'))

    form = SignupForm()
    square_kwargs = dict(
        SQUARE_ENVIRONMENT=os.environ.get('SQUARE_ENVIRONMENT', 'sandbox'),
        SQUARE_APP_ID=os.environ.get('SQUARE_APP_ID'),
        SQUARE_LOCATION_ID=os.environ.get('SQUARE_LOCATION_ID'),
    )

    if form.validate_on_submit():
        card_nonce = request.form.get('card_nonce', '').strip()
        if not card_nonce:
            flash('Please enter your card information to start your trial.', 'danger')
            return render_template('auth/signup.html', form=form, **square_kwargs)

        try:
            # Card is collected up front and stored, but nothing is charged
            # today - start_trial_with_card schedules a real Square
            # subscription to bill automatically once the trial ends (see
            # that function + app/tasks/billing.py for the one-time setup
            # fee, which rides along separately since a subscription object
            # can't carry a one-time charge).
            from app.core.models import Organization, User
            from app.core.billing_service import start_trial_with_card, compute_monthly_price, ActivationError
            from werkzeug.security import generate_password_hash
            from datetime import datetime, timedelta

            trial_ends_at = datetime.utcnow() + timedelta(days=30)

            # Pre-checked opt-out add-ons (form.want_pos/want_rental default
            # True) - marketing/ari are free, so always on. Facebook is
            # never offered here regardless of what's submitted - it's
            # still in development with only a one-site license, so it
            # can't actually be turned on for a new signup (see
            # billing_service.ADDON_MONTHLY_CENTS for what each costs).
            trial_modules = {
                'pos': form.want_pos.data,
                'rental': form.want_rental.data,
                'marketing': True,
                'ari': True,
                'facebook': False,
            }

            org = Organization(
                name=form.org_name.data,
                slug=form.subdomain.data.lower(),
                custom_domain=form.custom_domain.data.lower() if form.custom_domain.data else None,
                modules=trial_modules,
                monthly_price=compute_monthly_price(trial_modules),
                subscription_status='trial',
                trial_ends_at=trial_ends_at,
                plan_type='base'
            )
            db.session.add(org)
            db.session.flush() # Get ID

            # 5. Create User
            user = User(
                organization_id=org.id,
                username=form.email.data,
                email=form.email.data,
                password=generate_password_hash(form.password.data),
                role='admin',
                first_name=form.first_name.data,
                last_name=form.last_name.data,
                password_reset_required=False
            )
            db.session.add(user)
            db.session.flush()

            # Billing setup commits org + user + billing fields together on
            # success; raises (nothing committed yet) on failure, so a
            # declined/invalid card never leaves behind an orphaned org that
            # would block the dealer from retrying with the same subdomain.
            start_trial_with_card(
                org,
                card_nonce=card_nonce,
                contact_email=form.email.data,
                contact_name=f"{form.first_name.data} {form.last_name.data}".strip() or org.name,
                trial_end_date=trial_ends_at,
            )

            # 6. Send Welcome Email
            try:
                from app.core.email import send_welcome_email
                send_welcome_email(
                    dealer_name=org.name,
                    dealer_email=form.email.data,
                    username=user.username,
                    dealer_slug=org.slug,
                    custom_domain=org.custom_domain
                )
            except Exception as e:
                print(f"Warning: Failed to send welcome email: {e}")

            # 7. Send Admin Notification Email
            try:
                from app.core.email import send_dealer_admin_notification
                send_dealer_admin_notification(
                    dealer_name=org.name,
                    dealer_slug=org.slug,
                    custom_domain=org.custom_domain
                )
            except Exception as e:
                print(f"Warning: Failed to send admin notification: {e}")

            # 8. Login
            login_user(user)
            session['organization_id'] = org.id
            flash("Account created! Your 30-day free trial has started - we'll bill your card on file automatically once it ends.", 'success')
            return redirect(url_for('marketing.dashboard'))

        except ActivationError as e:
            db.session.rollback()
            flash(str(e), 'danger')
            return render_template('auth/signup.html', form=form, **square_kwargs)
        except Exception as e:
            db.session.rollback()
            print(f"Signup Error: {e}")
            flash('An unexpected error occurred. Please try again.', 'danger')

    if form.errors:
        print(f"DEBUG: Form validation failed: {form.errors}")

    return render_template('auth/signup.html', form=form, **square_kwargs)
