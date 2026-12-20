from flask import render_template, request, flash, redirect, url_for, g, current_app, jsonify
from flask_login import login_required, current_user
from werkzeug.security import generate_password_hash
from werkzeug.utils import secure_filename
import os
from app.core.extensions import db
from app.core.models import User
from . import settings_bp
from .forms import OrganizationSettingsForm, AddUserForm, EditUserForm, MarkupTierForm, ServiceForm, FinancingLenderForm
from itsdangerous import URLSafeSerializer
from app.core.multitenancy import global_tenant_bypass
from sqlalchemy.orm.attributes import flag_modified
from app.core.uploads import save_image_upload, UploadError


def _flash_form_errors(form):
    """Flashes each field's validation error by name, instead of one generic
    'correct the errors' message that leaves the user guessing which field."""
    for field_name, errors in form.errors.items():
        label = getattr(form, field_name).label.text
        for error in errors:
            flash(f"{label}: {error}", "danger")


@settings_bp.route('/settings/organization', methods=['GET', 'POST'])
@login_required
def organization():
    # Ensure only admins can access (basic check)
    org = g.current_org
    if not org:
        flash("No organization context found.", "danger")
        return redirect(url_for('main.index'))

    form = OrganizationSettingsForm()
    add_user_form = AddUserForm()
    edit_user_form = EditUserForm()

    # Get all users for this organization
    users = User.query.filter_by(organization_id=org.id).all()

    if request.method == 'GET':
        # Pre-populate form
        theme = org.theme_config or {}
        
        # SAFETY CHECK: Ensure modules is a dict
        modules = org.modules
        if not isinstance(modules, dict):
            modules = {}
        
        form.primary_color.data = theme.get('primaryColor', '#DC2626')

        # Identity
        form.slug.data = org.slug
        form.custom_domain.data = org.custom_domain or ""
        
        # ARI
        form.ari_dealer_id.data = org.ari_dealer_id

        # POS / Service rate defaults (stored in org.settings JSON as strings)
        from decimal import Decimal as _D
        _org_settings = org.settings or {}
        def _as_dec(v):
            try:
                return _D(str(v)) if v not in (None, '') else None
            except Exception:
                return None
        form.default_tax_rate.data = _as_dec(_org_settings.get('default_tax_rate'))
        form.default_labor_rate.data = _as_dec(_org_settings.get('default_labor_rate'))

        # QuickBooks export account names (defaults match QuickBooks' own standard account names)
        form.qb_income_account.data = _org_settings.get('qb_income_account') or 'Sales'
        form.qb_ar_account.data = _org_settings.get('qb_ar_account') or 'Accounts Receivable'

        # Facebook
        form.facebook_page_id.data = org.facebook_page_id
        form.facebook_access_token.data = org.facebook_access_token

        # Hero
        form.hero_title.data = theme.get('hero_title', f"Welcome to {org.name}")
        form.hero_tagline.data = theme.get('hero_tagline', "Your Premium Destination for Power Equipment, Parts, and Service.")
        form.footer_tagline.data = theme.get('footer_tagline', "Your trusted power equipment dealer.")

        # Contact
        form.contact_phone.data = theme.get('contact_phone', "(555) 123-4567")
        form.contact_email.data = theme.get('contact_email', "sales@example.com")
        form.contact_address.data = theme.get('contact_address', "1234 Equipment Lane, Mower City, ST 12345")
        form.contact_text.data = theme.get('contact_text', "We are here to help you with all your power equipment needs.")

        # Social Media
        form.social_facebook.data = theme.get('social_facebook', '')
        form.social_instagram.data = theme.get('social_instagram', '')
        form.social_twitter.data = theme.get('social_twitter', '')
        form.social_linkedin.data = theme.get('social_linkedin', '')
        form.social_youtube.data = theme.get('social_youtube', '')
        form.social_bluesky.data = theme.get('social_bluesky', '')

    # SaaS Admin check (either real Org 1 user, or impersonating)
    from flask import session
    is_saas_admin = session.get('impersonation_origin_org') is not None or g.current_org.id == 1
    
    if not is_saas_admin:
        form.slug.render_kw = {'readonly': True}

    if form.validate_on_submit():
        # Update Org
        # Update Theme
        new_theme = org.theme_config or {}
        new_theme['primaryColor'] = form.primary_color.data
        new_theme['primary_color'] = form.primary_color.data
        
        # Handle Logo Upload
        if form.company_logo.data:
            f = form.company_logo.data
            filename = secure_filename(f"{org.id}_logo_{f.filename}")
            
            # Ensure upload path exists
            upload_dir = os.path.join(current_app.root_path, 'static/uploads/logos')
            os.makedirs(upload_dir, exist_ok=True)
            
            file_path = os.path.join(upload_dir, filename)
            f.save(file_path)
            
            # Save relative URL for frontend
            new_theme['logo_url'] = f"/static/uploads/logos/{filename}"
        
        # Handle Brand Logos
        brand_logos = new_theme.get('brand_logos', {})
        brand_logo_urls = new_theme.get('brand_logo_urls', {})

        for i in range(1, 17):  # 16 slots - see forms.py for why that cap
            field_name = f'brand_logo_{i}'
            field = getattr(form, field_name)
            if field.data:
                f = field.data
                filename = secure_filename(f"{org.id}_brand_{i}_{f.filename}")
                upload_dir = os.path.join(current_app.root_path, 'static/uploads/brands')
                os.makedirs(upload_dir, exist_ok=True)
                file_path = os.path.join(upload_dir, filename)
                f.save(file_path)
                brand_logos[str(i)] = f"/static/uploads/brands/{filename}"

            # Handle brand logo URL links
            url_field_name = f'brand_logo_url_{i}'
            if url_field_name in request.form:
                url_value = request.form.get(url_field_name, '').strip()
                if url_value:
                    brand_logo_urls[str(i)] = url_value
                elif str(i) in brand_logo_urls:
                    del brand_logo_urls[str(i)]

        new_theme['brand_logos'] = brand_logos
        new_theme['brand_logo_urls'] = brand_logo_urls
            
        # Save Text Customizations
        new_theme['hero_title'] = form.hero_title.data
        new_theme['hero_tagline'] = form.hero_tagline.data
        new_theme['footer_tagline'] = form.footer_tagline.data
        new_theme['contact_phone'] = form.contact_phone.data
        new_theme['contact_email'] = form.contact_email.data
        new_theme['contact_address'] = form.contact_address.data
        new_theme['contact_text'] = form.contact_text.data

        # Save Social Media URLs
        new_theme['social_facebook'] = form.social_facebook.data
        new_theme['social_instagram'] = form.social_instagram.data
        new_theme['social_twitter'] = form.social_twitter.data
        new_theme['social_linkedin'] = form.social_linkedin.data
        new_theme['social_youtube'] = form.social_youtube.data
        new_theme['social_bluesky'] = form.social_bluesky.data

        org.theme_config = new_theme
        
        # Update Columns - Only allow slug/custom_domain update if SaaS Admin.
        # Guard on the field actually being present in the submitted form: this
        # field isn't rendered for non-SaaS-admin dealers, and formerly wasn't
        # rendered at all here, so any save silently nulled out an existing
        # custom_domain even when the dealer was only editing an unrelated tab.
        if is_saas_admin:
            org.slug = form.slug.data
            if 'custom_domain' in request.form:
                org.custom_domain = form.custom_domain.data.lower() if form.custom_domain.data else None
            
        org.ari_dealer_id = form.ari_dealer_id.data

        # POS / Service rate defaults -> org.settings JSON
        new_settings = dict(org.settings or {})
        new_settings['default_tax_rate'] = (
            str(form.default_tax_rate.data) if form.default_tax_rate.data is not None else None)
        new_settings['default_labor_rate'] = (
            str(form.default_labor_rate.data) if form.default_labor_rate.data is not None else None)
        new_settings['qb_income_account'] = (form.qb_income_account.data or '').strip() or 'Sales'
        new_settings['qb_ar_account'] = (form.qb_ar_account.data or '').strip() or 'Accounts Receivable'
        org.settings = new_settings
        flag_modified(org, "settings")

        # Facebook - Skip manual update if empty (handled by OAuth)
        # org.facebook_page_id = form.facebook_page_id.data
        # org.facebook_access_token = form.facebook_access_token.data
        
        # Module flags (pos / facebook / ari) are managed exclusively from the
        # super-admin dashboard now, so nothing module-related is written here.

        flag_modified(org, "theme_config")

        db.session.commit()

        flash("Settings updated successfully.", "success")
        # Redirect back to whichever tab was active (tracked via the
        # active_tab hidden field), not always the default "Branding" tab -
        # otherwise saving from Site Content (e.g. brand logo uploads)
        # dumps you on a different tab with no easy way to confirm what
        # actually saved.
        allowed_tabs = {'branding', 'content', 'integrations', 'users'}
        active_tab = request.form.get('active_tab', 'branding')
        if active_tab not in allowed_tabs:
            active_tab = 'branding'
        return redirect(url_for('settings.organization') + f'#{active_tab}')

    active_tab = None
    if request.method == 'POST' and form.errors:
        # validate_on_submit() failing (e.g. an unsupported file extension
        # on one of the brand logo uploads) previously just silently
        # re-rendered the form with nothing saved and no explanation -
        # looked identical to "it saved some images and not others" from
        # the user's side. Surface exactly what failed instead.
        messages = []
        for field_name, errors in form.errors.items():
            field = getattr(form, field_name, None)
            label = field.label.text if field is not None else field_name
            for err in errors:
                messages.append(f"{label}: {err}")
        flash("Couldn't save - " + "; ".join(messages), "danger")

        # This path re-renders directly rather than redirecting, so the
        # usual "echo active_tab back as a URL hash" trick doesn't apply -
        # pass it straight to the template instead so the same tab stays
        # open instead of resetting to Branding on a failed save too.
        submitted_tab = request.form.get('active_tab', 'branding')
        active_tab = submitted_tab if submitted_tab in {'branding', 'content', 'integrations', 'users'} else 'branding'

    return render_template('settings/organization.html', form=form, add_user_form=add_user_form, edit_user_form=edit_user_form, users=users, active_tab=active_tab)


@settings_bp.route('/settings/organization/brand-logo/<int:slot>', methods=['POST'])
@login_required
def save_brand_logo(slot):
    """
    AJAX endpoint for the per-slot "Save" button on each brand carousel
    card - updates just that one slot's logo/URL instead of requiring the
    whole page-wide settings form to be submitted. Can't be a nested
    <form> (that slot's card already sits inside #settingsForm), so this
    is a fetch() call from the template's JS instead; returns JSON rather
    than a redirect.
    """
    from app.core.uploads import save_image_upload, UploadError

    org = g.current_org
    if not org or not (1 <= slot <= 16):
        return jsonify({'success': False, 'error': 'Invalid request.'}), 400

    theme = dict(org.theme_config or {})
    brand_logos = dict(theme.get('brand_logos', {}))
    brand_logo_urls = dict(theme.get('brand_logo_urls', {}))

    logo = request.files.get('logo')
    if logo and logo.filename:
        try:
            brand_logos[str(slot)] = save_image_upload(logo, 'brands', org.id)
        except UploadError as e:
            return jsonify({'success': False, 'error': str(e)}), 400

    url_value = (request.form.get('url') or '').strip()
    if url_value:
        brand_logo_urls[str(slot)] = url_value
    elif str(slot) in brand_logo_urls:
        del brand_logo_urls[str(slot)]

    theme['brand_logos'] = brand_logos
    theme['brand_logo_urls'] = brand_logo_urls
    org.theme_config = theme
    flag_modified(org, 'theme_config')
    db.session.commit()

    return jsonify({
        'success': True,
        'image_url': brand_logos.get(str(slot)),
        'message': f'Brand logo {slot} saved.',
    })


@settings_bp.route('/settings/users/add', methods=['POST'])
@login_required
def add_user():
    org = g.current_org
    form = AddUserForm()
    
    if form.validate_on_submit():
        # Check if username already exists in this organization
        existing_user = User.query.filter_by(username=form.username.data, organization_id=org.id).first()
        if existing_user:
            flash(f"Username '{form.username.data}' is already taken in your organization.", "danger")
            return redirect(url_for('settings.organization') + "#users")

        # Same for email - the (email, organization_id) pair is unique in the DB.
        if form.email.data and User.query.filter_by(email=form.email.data, organization_id=org.id).first():
            flash(f"Email '{form.email.data}' is already in use by another user in your organization.", "danger")
            return redirect(url_for('settings.organization') + "#users")

        new_user = User(
            username=form.username.data,
            email=form.email.data,
            password=generate_password_hash(form.password.data),
            role=form.role.data,
            can_send_customer_comms=form.can_send_customer_comms.data,
            organization_id=org.id,
            password_reset_required=True
        )
        db.session.add(new_user)
        db.session.commit()
        
        flash(f"User {new_user.username} added successfully. They will be required to change their password on first login.", "success")
        return redirect(url_for('settings.organization') + "#users")
    
    flash("Error adding user. Please check the form.", "danger")
    return redirect(url_for('settings.organization') + "#users")

@settings_bp.route('/settings/users/<int:user_id>/edit', methods=['POST'])
@login_required
def edit_user(user_id):
    org = g.current_org
    user = User.query.get_or_404(user_id)
    
    # Safety check
    if user.organization_id != org.id:
        flash("Unauthorized.", "danger")
        return redirect(url_for('settings.organization'))
        
    form = EditUserForm()
    if form.validate_on_submit():
        clash = User.query.filter_by(email=form.email.data, organization_id=org.id).first()
        if form.email.data and clash and clash.id != user.id:
            flash(f"Email '{form.email.data}' is already in use by another user in your organization.", "danger")
            return redirect(url_for('settings.organization') + "#users")

        # Don't let the org's last admin demote themselves (or be demoted) -
        # role is now actually enforced (status/technician/user-management
        # actions are admin-gated), so losing the last admin would lock
        # everyone in the org out of those screens with no way back in.
        if user.role == 'admin' and form.role.data != 'admin':
            other_admins = User.query.filter(User.organization_id == org.id, User.role == 'admin', User.id != user.id).count()
            if other_admins == 0:
                flash(f"Can't change {user.username}'s role - they're the only Admin on this account. Make someone else Admin first.", "danger")
                return redirect(url_for('settings.organization') + "#users")

        user.email = form.email.data
        user.role = form.role.data
        user.can_send_customer_comms = form.can_send_customer_comms.data
        db.session.commit()
        flash(f"User {user.username} updated successfully.", "success")
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"Error in {field}: {error}", "danger")
                
    return redirect(url_for('settings.organization') + "#users")

@settings_bp.route('/settings/users/<int:user_id>/delete', methods=['POST'])
@login_required
def delete_user(user_id):
    org = g.current_org
    user = User.query.get_or_404(user_id)
    
    # Safety checks
    if user.organization_id != org.id:
        flash("Unauthorized.", "danger")
        return redirect(url_for('settings.organization'))
        
    if user.id == current_user.id:
        flash("You cannot delete your own account.", "warning")
        return redirect(url_for('settings.organization') + "#users")

    if user.role == 'admin':
        other_admins = User.query.filter(User.organization_id == org.id, User.role == 'admin', User.id != user.id).count()
        if other_admins == 0:
            flash(f"Can't delete {user.username} - they're the only Admin on this account. Make someone else Admin first.", "danger")
            return redirect(url_for('settings.organization') + "#users")

    db.session.delete(user)
    db.session.commit()
    
    flash(f"User {user.username} has been removed.", "success")
    return redirect(url_for('settings.organization') + "#users")

@settings_bp.route('/settings/users/<int:user_id>/send-password-reset', methods=['POST'])
@login_required
def send_user_password_reset(user_id):
    """Dealer-admin equivalent of the Super Admin panel's org-1-only temp
    password tool - scoped to the admin's own organization. Rather than
    generating a temp password the admin has to relay to the user, this
    emails the user a self-service reset link (same token mechanism as
    auth.reset_password_token), since a dealer admin typically isn't in
    direct contact with their staff the way the SaaS operator is."""
    from itsdangerous import URLSafeTimedSerializer
    org = g.current_org
    user = User.query.get_or_404(user_id)

    if user.organization_id != org.id:
        flash("Unauthorized.", "danger")
        return redirect(url_for('settings.organization'))

    if not user.email:
        flash(f"{user.username} doesn't have an email address on file - add one first.", "danger")
        return redirect(url_for('settings.organization') + "#users")

    s = URLSafeTimedSerializer(current_app.config['SECRET_KEY'], salt='password-reset')
    token = s.dumps({'user_id': user.id})
    # Build from the org directly (same reasoning as super_admin.reset_user_password)
    # rather than _external=True - this route only "worked" by coincidence
    # today, since a dealer-admin is normally already browsing their own
    # subdomain when they trigger it, not because the host was actually
    # derived correctly.
    reset_url = f"{org.public_base_url}/auth/reset-password/{token}"

    from app.core.email import send_password_reset_email
    if send_password_reset_email(user, reset_url, org_name=org.name):
        flash(f"Password reset email sent to {user.email}.", "success")
    else:
        flash("Couldn't send the reset email - check mail settings and try again.", "danger")

    return redirect(url_for('settings.organization') + "#users")

@settings_bp.route('/settings/facebook/connect')
@login_required
def facebook_connect():
    from app.integrations.facebook_oauth import FacebookOAuth
    
    # Sign a state token to maintain context across subdomains
    s = URLSafeSerializer(current_app.config['SECRET_KEY'])
    state_data = {
        'user_id': current_user.id,
        'org_id': g.current_org.id,
        'host': request.host
    }
    state_token = s.dumps(state_data)
    
    oauth = FacebookOAuth()
    # Use bentcrankshaft.com as the root domain for the callback
    callback_url = "https://bentcrankshaft.com/settings/facebook/callback"
    target_url = oauth.get_connect_url(callback_url, state=state_token)
    current_app.logger.error(f"DEBUG_OAUTH: Redirecting to Facebook with URL: {target_url}")
    return redirect(target_url)

@settings_bp.route('/settings/facebook/callback')
def facebook_callback():
    from app.integrations.facebook_oauth import FacebookOAuth
    from app.core.models import Organization, User
    from datetime import datetime, timedelta
    
    code = request.args.get('code')
    state_token = request.args.get('state')
    
    if not code or not state_token:
        flash("Authorization failed: Missing data.", "danger")
        # If we reach here without state, we can't easily redirect back to subdomain
        return redirect(url_for('main.index'))
        
    # 0. Verify State and restore context
    try:
        s = URLSafeSerializer(current_app.config['SECRET_KEY'])
        state_data = s.loads(state_token)
        user_id = int(state_data['user_id'])
        org_id = int(state_data['org_id'])
        original_host = state_data['host']
    except Exception as e:
        current_app.logger.error(f"OAUTH: State verification failed: {str(e)}")
        flash("Security check failed. Please try again.", "danger")
        return redirect(url_for('main.index'))

    # Load context manually since we bypassed @login_required
    # We must bypass the tenant filter to find the user/org from the root domain
    with global_tenant_bypass():
        user = db.session.query(User).filter_by(id=user_id).first()
        org = db.session.query(Organization).filter_by(id=org_id).first()
    
    if not user or not org:
        flash("Connection context lost.", "danger")
        if 'original_host' in locals():
            return redirect(f"https://{original_host}/settings/organization#integrations")
        return redirect(url_for('main.index'))
        
    oauth = FacebookOAuth()
    callback_url = "https://bentcrankshaft.com/settings/facebook/callback"
    
    # 1. Exchange Code for User Token (Short-lived)
    short_token = oauth.exchange_code_for_token(code, callback_url)
    if not short_token:
        flash("Failed to retrieve access token from Facebook.", "danger")
        return redirect(f"https://{original_host}/settings/organization#integrations")
        
    # 2. Exchange for Long-lived User Token
    long_token = oauth.get_long_lived_user_token(short_token)
    if not long_token:
        flash("Failed to secure long-lived access token.", "danger")
        return redirect(f"https://{original_host}/settings/organization#integrations")
        
    # 3. Store User Token
    org.facebook_user_token = long_token
    db.session.commit()
    
    # 4. Fetch Pages
    pages = oauth.get_managed_pages(long_token)
    if not pages:
        flash("No Facebook Pages found for your account.", "warning")
        return redirect(f"https://{original_host}/settings/organization#integrations")
        
    # 5. Auto-select if only one page
    if len(pages) == 1:
        page = pages[0]
        org.facebook_page_id = page['id']
        org.facebook_access_token = page['access_token']
        org.facebook_page_token_expires = datetime.utcnow() + timedelta(days=60) 
        db.session.commit()
        flash(f"Connected to Facebook Page: {page['name']}", "success")
        return redirect(f"https://{original_host}/settings/organization#integrations")
        
    # 6. If multiple, show selection screen
    # Note: selection screen might need to handle host as well, but for now 
    # we'll assume they can select from here or we can pass host to selection page
    return render_template('settings/facebook_select.html', pages=pages, original_host=original_host)

@settings_bp.route('/settings/facebook/select/<page_id>')
@login_required
def facebook_select_page(page_id):
    from app.integrations.facebook_oauth import FacebookOAuth
    from datetime import datetime, timedelta
    
    original_host = request.args.get('original_host')
    org = g.current_org
    if not org.facebook_user_token:
        flash("Session expired during connection. Please try again.", "danger")
        return redirect(url_for('settings.organization'))
        
    oauth = FacebookOAuth()
    pages = oauth.get_managed_pages(org.facebook_user_token)
    
    selected_page = next((p for p in pages if p['id'] == page_id), None)
    if not selected_page:
        flash("Invalid page selection.", "danger")
        return redirect(url_for('settings.organization'))
        
    org.facebook_page_id = selected_page['id']
    org.facebook_access_token = selected_page['access_token']
    org.facebook_page_token_expires = datetime.utcnow() + timedelta(days=60)
    db.session.commit()
    
    flash(f"Connected to Facebook Page: {selected_page['name']}", "success")
    if original_host:
        return redirect(f"https://{original_host}/settings/organization#integrations")
    return redirect(url_for('settings.organization'))

@settings_bp.route('/settings/facebook/disconnect', methods=['POST'])
@login_required
def facebook_disconnect():
    org = g.current_org
    org.facebook_page_id = None
    org.facebook_access_token = None
    org.facebook_user_token = None
    org.facebook_page_token_expires = None
    db.session.commit()
    
    flash("Disconnected from Facebook.", "info")
    return redirect(url_for('settings.organization'))

@settings_bp.route('/test-facebook', methods=['POST'])
@login_required
def test_facebook():
    """Test Facebook credentials"""
    from app.integrations.facebook import FacebookService
    import json
    
    org = g.current_org
    
    if not org.facebook_page_id or not org.facebook_access_token:
        return json.dumps({'success': False, 'message': 'Facebook credentials not configured'}), 400
    
    fb_service = FacebookService(org.facebook_page_id, org.facebook_access_token)
    success, error = fb_service.verify_credentials()
    
    if success:
        return json.dumps({'success': True, 'message': 'Facebook connection successful!'}), 200
    else:
        return json.dumps({'success': False, 'message': error}), 400


@settings_bp.route('/settings/onboarding', methods=['GET'])
@login_required
def onboarding():
    org = g.current_org
    if not org:
        flash("No organization context found.", "danger")
        return redirect(url_for('main.index'))
    
    # If already completed, redirect to settings
    if org.onboarding_complete:
        return redirect(url_for('settings.organization'))
    
    form = OrganizationSettingsForm()
    
    # Pre-populate with defaults/existing data
    theme = org.theme_config or {}
    form.primary_color.data = theme.get('primaryColor', '#0d6efd')
    form.hero_title.data = theme.get('hero_title', f"Welcome to {org.name}")
    form.hero_tagline.data = theme.get('hero_tagline', 'Your Premium Destination for Power Equipment, Parts, and Service.')
    form.contact_phone.data = theme.get('contact_phone', '')
    form.contact_email.data = theme.get('contact_email', '')
    form.contact_address.data = theme.get('contact_address', '')
    
    return render_template('settings/onboarding.html', form=form)


@settings_bp.route('/settings/onboarding/save', methods=['POST'])
@login_required
def onboarding_save():
    org = g.current_org
    if not org:
        flash("No organization context found.", "danger")
        return redirect(url_for('main.index'))
    
    form = OrganizationSettingsForm()
    
    # Save branding, content, and contact info
    new_theme = org.theme_config or {}
    new_theme['primaryColor'] = form.primary_color.data
    
    # Handle Logo Upload
    if form.company_logo.data:
        f = form.company_logo.data
        filename = secure_filename(f"{org.id}_logo_{f.filename}")
        upload_dir = os.path.join(current_app.root_path, 'static/uploads/logos')
        os.makedirs(upload_dir, exist_ok=True)
        file_path = os.path.join(upload_dir, filename)
        f.save(file_path)
        new_theme['logo_url'] = f"/static/uploads/logos/{filename}"
    
    # Content
    new_theme['hero_title'] = form.hero_title.data
    new_theme['hero_tagline'] = form.hero_tagline.data

    # Contact
    new_theme['contact_phone'] = form.contact_phone.data
    new_theme['contact_email'] = form.contact_email.data
    new_theme['contact_address'] = form.contact_address.data

    # Social Media
    new_theme['social_facebook'] = form.social_facebook.data
    new_theme['social_instagram'] = form.social_instagram.data
    new_theme['social_twitter'] = form.social_twitter.data
    new_theme['social_linkedin'] = form.social_linkedin.data
    new_theme['social_youtube'] = form.social_youtube.data
    new_theme['social_bluesky'] = form.social_bluesky.data

    org.theme_config = new_theme
    org.onboarding_complete = True
    
    flag_modified(org, "theme_config")
    
    db.session.commit()
    
    flash("Your site setup is complete! Welcome aboard. 🎉", "success")
    return redirect(url_for('marketing.dashboard'))


@settings_bp.route('/settings/onboarding/skip', methods=['POST'])
@login_required
def onboarding_skip():
    """"Skip for now" on the wizard - marks onboarding done without saving
    any of the form's fields, so the dashboard's onboarding_complete guard
    (marketing/routes.py's dashboard()) stops bouncing them straight back
    here. They can always finish setup later from full Settings."""
    org = g.current_org
    if not org:
        flash("No organization context found.", "danger")
        return redirect(url_for('main.index'))

    org.onboarding_complete = True
    db.session.commit()
    return redirect(url_for('marketing.dashboard'))


@settings_bp.route('/settings/markup-tiers', methods=['GET'])
@login_required
def markup_tiers():
    from app.core.models import MarkupTier
    org = g.current_org
    if not org:
        flash("No organization context found.", "danger")
        return redirect(url_for('main.index'))

    tiers = MarkupTier.query.filter_by(organization_id=org.id).order_by(MarkupTier.min_cost).all()
    form = MarkupTierForm()
    return render_template('settings/markup_tiers.html', tiers=tiers, form=form)

@settings_bp.route('/settings/markup-tiers/add', methods=['POST'])
@login_required
def add_markup_tier():
    from app.core.models import MarkupTier
    org = g.current_org
    form = MarkupTierForm()

    if form.validate_on_submit():
        if form.max_cost.data is not None and form.max_cost.data < form.min_cost.data:
            flash("'Cost To' must be greater than or equal to 'Cost From'.", "danger")
        else:
            tier = MarkupTier(
                organization_id=org.id,
                min_cost=form.min_cost.data,
                max_cost=form.max_cost.data,
                markup_percent=form.markup_percent.data
            )
            db.session.add(tier)
            db.session.commit()
            from app.core.pricing_service import recalculate_extended_prices
            changed = recalculate_extended_prices(org.id)
            flash(f"Markup tier added. Recalculated prices for {changed} part(s).", "success")
    else:
        _flash_form_errors(form)

    return redirect(url_for('settings.markup_tiers'))

@settings_bp.route('/settings/markup-tiers/<int:tier_id>/edit', methods=['POST'])
@login_required
def edit_markup_tier(tier_id):
    from app.core.models import MarkupTier
    org = g.current_org
    tier = MarkupTier.query.filter_by(id=tier_id, organization_id=org.id).first_or_404()
    form = MarkupTierForm()

    if form.validate_on_submit():
        if form.max_cost.data is not None and form.max_cost.data < form.min_cost.data:
            flash("'Cost To' must be greater than or equal to 'Cost From'.", "danger")
        else:
            tier.min_cost = form.min_cost.data
            tier.max_cost = form.max_cost.data
            tier.markup_percent = form.markup_percent.data
            db.session.commit()
            from app.core.pricing_service import recalculate_extended_prices
            changed = recalculate_extended_prices(org.id)
            flash(f"Markup tier updated. Recalculated prices for {changed} part(s).", "success")
    else:
        _flash_form_errors(form)

    return redirect(url_for('settings.markup_tiers'))

@settings_bp.route('/settings/markup-tiers/<int:tier_id>/delete', methods=['POST'])
@login_required
def delete_markup_tier(tier_id):
    from app.core.models import MarkupTier
    org = g.current_org
    tier = MarkupTier.query.filter_by(id=tier_id, organization_id=org.id).first_or_404()
    db.session.delete(tier)
    db.session.commit()
    from app.core.pricing_service import recalculate_extended_prices
    changed = recalculate_extended_prices(org.id)
    flash(f"Markup tier removed. Recalculated prices for {changed} part(s).", "success")
    return redirect(url_for('settings.markup_tiers'))


# ====== INVOICE PAYMENT OPTIONS ======

_PO_KINDS = ('link', 'qr', 'text')
_PO_IMAGE_EXT = {'.png', '.jpg', '.jpeg', '.gif', '.webp', '.svg'}


def _save_po_image(file_storage, org_id):
    import uuid
    ext = os.path.splitext(file_storage.filename)[1].lower()
    if ext not in _PO_IMAGE_EXT:
        return None, "Image must be a PNG, JPG, GIF, WEBP or SVG."
    upload_dir = os.path.join(current_app.root_path, 'static', 'uploads', 'invoice_qr', str(org_id))
    os.makedirs(upload_dir, exist_ok=True)
    name = f"{uuid.uuid4().hex}{ext}"
    file_storage.save(os.path.join(upload_dir, name))
    return f"/static/uploads/invoice_qr/{org_id}/{name}", None


def _apply_po_form(opt, org_id, form, files):
    """Populate an InvoicePaymentOption from request form/files. Returns error str or None."""
    from app.core.qr_service import generate_qr, delete_qr

    kind = form.get('kind', '')
    label = form.get('label', '').strip()
    if kind not in _PO_KINDS:
        return "Choose a type."
    if not label:
        return "Give it a label."

    opt.kind = kind
    opt.label = label
    opt.always_show = bool(form.get('always_show'))
    try:
        opt.sort_order = int(form.get('sort_order') or 0)
    except ValueError:
        opt.sort_order = 0

    if kind == 'link':
        url = form.get('url', '').strip()
        if not url:
            return "Enter the payment URL."
        opt.url = url
        opt.body_text = None
        if opt.image_url:
            delete_qr(opt.image_url)
            opt.image_url = None

    elif kind == 'text':
        body = form.get('body_text', '').strip()
        if not body:
            return "Enter the note text."
        opt.body_text = body
        opt.url = None
        if opt.image_url:
            delete_qr(opt.image_url)
            opt.image_url = None

    else:  # qr
        opt.body_text = None
        source = form.get('qr_source', 'url')
        upload = files.get('qr_image')
        if source == 'upload' and upload and upload.filename:
            new_url, err = _save_po_image(upload, org_id)
            if err:
                return err
            if opt.image_url:
                delete_qr(opt.image_url)
            opt.image_url = new_url
            opt.url = None
        else:
            url = form.get('url', '').strip()
            if not url:
                return "Enter a URL to build the QR code from, or upload an image."
            # regenerate only if the URL changed or there's no image yet
            if url != (opt.url or '') or not opt.image_url:
                opt.image_url = generate_qr(org_id, url, replace_url=opt.image_url)
            opt.url = url
    return None


@settings_bp.route('/settings/invoice-options', methods=['GET'])
@login_required
def invoice_payment_options():
    from app.core.models import InvoicePaymentOption
    org = g.current_org
    if not org:
        return redirect(url_for('main.index'))
    options = (InvoicePaymentOption.query.filter_by(organization_id=org.id)
               .order_by(InvoicePaymentOption.sort_order, InvoicePaymentOption.id).all())
    return render_template('settings/invoice_payment_options.html', options=options)


@settings_bp.route('/settings/invoice-options/add', methods=['POST'])
@login_required
def add_invoice_payment_option():
    from app.core.models import InvoicePaymentOption
    org = g.current_org
    opt = InvoicePaymentOption(organization_id=org.id)
    err = _apply_po_form(opt, org.id, request.form, request.files)
    if err:
        flash(err, "danger")
    else:
        db.session.add(opt)
        db.session.commit()
        flash("Payment option added.", "success")
    return redirect(url_for('settings.invoice_payment_options'))


@settings_bp.route('/settings/invoice-options/<int:opt_id>/edit', methods=['POST'])
@login_required
def edit_invoice_payment_option(opt_id):
    from app.core.models import InvoicePaymentOption
    org = g.current_org
    opt = InvoicePaymentOption.query.filter_by(id=opt_id, organization_id=org.id).first_or_404()
    err = _apply_po_form(opt, org.id, request.form, request.files)
    if err:
        flash(err, "danger")
    else:
        db.session.commit()
        flash("Payment option updated.", "success")
    return redirect(url_for('settings.invoice_payment_options'))


@settings_bp.route('/settings/invoice-options/<int:opt_id>/delete', methods=['POST'])
@login_required
def delete_invoice_payment_option(opt_id):
    from app.core.models import InvoicePaymentOption
    from app.core.qr_service import delete_qr
    org = g.current_org
    opt = InvoicePaymentOption.query.filter_by(id=opt_id, organization_id=org.id).first_or_404()
    if opt.image_url:
        delete_qr(opt.image_url)
    db.session.delete(opt)
    db.session.commit()
    flash("Payment option removed.", "success")
    return redirect(url_for('settings.invoice_payment_options'))


# ====== SERVICE MANAGER ======

PRELOADED_SERVICES = [
    "Chainsaw Service",
    "Generator Service",
    "Leaf Blower Service",
    "Power Washer Service",
    "Push/Walk-Behind Mower Service",
    "Riding Mower/Zero-Turn Service",
    "Snowthrower Service",
    "Trimmer/Edger Service",
    "Tractor Service",
    "UTV/ATV Service",
    "Tiller/Cultivator Service",
]


@settings_bp.route('/settings/services', methods=['GET'])
@login_required
def services():
    from app.core.models import DealerService
    org = g.current_org
    if not org:
        flash("No organization context found.", "danger")
        return redirect(url_for('main.index'))

    items = (DealerService.query.filter_by(organization_id=org.id)
             .order_by(DealerService.sort_order, DealerService.id).all())
    form = ServiceForm()
    return render_template('settings/services.html', services=items, form=form)


@settings_bp.route('/settings/services/add', methods=['POST'])
@login_required
def add_service():
    from app.core.models import DealerService
    from sqlalchemy import func as sa_func
    org = g.current_org
    form = ServiceForm()

    if form.validate_on_submit():
        max_sort = db.session.query(sa_func.max(DealerService.sort_order)).filter_by(
            organization_id=org.id).scalar() or 0
        svc = DealerService(
            organization_id=org.id,
            name=form.name.data,
            price=form.price.data,
            allow_web_scheduling=form.allow_web_scheduling.data,
            sort_order=max_sort + 1,
        )
        if form.image.data:
            try:
                svc.image_url = save_image_upload(form.image.data, 'services', org.id)
            except UploadError as e:
                flash(str(e), "danger")
                return redirect(url_for('settings.services'))
        db.session.add(svc)
        db.session.commit()
        flash("Service added.", "success")
    else:
        _flash_form_errors(form)

    return redirect(url_for('settings.services'))


@settings_bp.route('/settings/services/<int:service_id>/edit', methods=['POST'])
@login_required
def edit_service(service_id):
    from app.core.models import DealerService
    org = g.current_org
    svc = DealerService.query.filter_by(id=service_id, organization_id=org.id).first_or_404()
    form = ServiceForm()

    if form.validate_on_submit():
        svc.name = form.name.data
        svc.price = form.price.data
        svc.allow_web_scheduling = form.allow_web_scheduling.data
        if form.image.data:
            try:
                svc.image_url = save_image_upload(form.image.data, 'services', org.id)
            except UploadError as e:
                flash(str(e), "danger")
                return redirect(url_for('settings.services'))
        elif request.form.get('remove_image'):
            svc.image_url = None
        db.session.commit()
        flash("Service updated.", "success")
    else:
        _flash_form_errors(form)

    return redirect(url_for('settings.services'))


@settings_bp.route('/settings/services/<int:service_id>/delete', methods=['POST'])
@login_required
def delete_service(service_id):
    from app.core.models import DealerService
    org = g.current_org
    svc = DealerService.query.filter_by(id=service_id, organization_id=org.id).first_or_404()
    db.session.delete(svc)
    db.session.commit()
    flash("Service removed.", "success")
    return redirect(url_for('settings.services'))


@settings_bp.route('/settings/services/<int:service_id>/toggle-active', methods=['POST'])
@login_required
def toggle_service_active(service_id):
    """AJAX: flip a single service's active flag from the Service Manager list."""
    from app.core.models import DealerService
    svc = DealerService.query.filter_by(id=service_id, organization_id=g.current_org.id).first()
    if not svc:
        return jsonify({'error': 'Service not found'}), 404
    svc.is_active = not svc.is_active
    db.session.commit()
    return jsonify({'id': svc.id, 'is_active': svc.is_active})


@settings_bp.route('/settings/services/<int:service_id>/move/<direction>', methods=['POST'])
@login_required
def move_service(service_id, direction):
    from app.core.models import DealerService
    org = g.current_org
    svc = DealerService.query.filter_by(id=service_id, organization_id=org.id).first_or_404()

    items = (DealerService.query.filter_by(organization_id=org.id)
             .order_by(DealerService.sort_order, DealerService.id).all())
    idx = next((i for i, s in enumerate(items) if s.id == svc.id), None)
    if idx is None:
        return redirect(url_for('settings.services'))

    swap_idx = idx - 1 if direction == 'up' else idx + 1 if direction == 'down' else None
    if swap_idx is not None and 0 <= swap_idx < len(items):
        other = items[swap_idx]
        svc.sort_order, other.sort_order = other.sort_order, svc.sort_order
        db.session.commit()

    return redirect(url_for('settings.services'))


@settings_bp.route('/settings/services/seed', methods=['POST'])
@login_required
def seed_services():
    from app.core.models import DealerService
    from sqlalchemy import func as sa_func
    org = g.current_org

    existing_names = {
        s.name.strip().lower()
        for s in DealerService.query.filter_by(organization_id=org.id).all()
    }
    max_sort = db.session.query(sa_func.max(DealerService.sort_order)).filter_by(
        organization_id=org.id).scalar() or 0

    added = 0
    for name in PRELOADED_SERVICES:
        if name.strip().lower() in existing_names:
            continue
        max_sort += 1
        db.session.add(DealerService(
            organization_id=org.id, name=name, sort_order=max_sort,
            is_active=True, allow_web_scheduling=False,
        ))
        added += 1

    if added:
        db.session.commit()
        flash(f"Added {added} pre-loaded service(s).", "success")
    else:
        flash("All pre-loaded services are already in your list.", "info")

    return redirect(url_for('settings.services'))


# ====== FINANCING LENDERS ======

@settings_bp.route('/settings/financing', methods=['GET'])
@login_required
def financing():
    from app.core.models import FinancingLender
    org = g.current_org
    if not org:
        flash("No organization context found.", "danger")
        return redirect(url_for('main.index'))

    items = (FinancingLender.query.filter_by(organization_id=org.id)
             .order_by(FinancingLender.sort_order, FinancingLender.id).all())
    form = FinancingLenderForm()
    return render_template('settings/financing.html', lenders=items, form=form)


@settings_bp.route('/settings/financing/add', methods=['POST'])
@login_required
def add_financing_lender():
    from app.core.models import FinancingLender
    from sqlalchemy import func as sa_func
    org = g.current_org
    form = FinancingLenderForm()

    if form.validate_on_submit():
        max_sort = db.session.query(sa_func.max(FinancingLender.sort_order)).filter_by(
            organization_id=org.id).scalar() or 0
        lender = FinancingLender(
            organization_id=org.id,
            name=form.name.data,
            url=form.url.data,
            description=form.description.data,
            sort_order=max_sort + 1,
        )
        if form.logo.data:
            try:
                lender.logo_url = save_image_upload(form.logo.data, 'financing', org.id)
            except UploadError as e:
                flash(str(e), "danger")
                return redirect(url_for('settings.financing'))
        db.session.add(lender)
        db.session.commit()
        flash("Lender added.", "success")
    else:
        _flash_form_errors(form)

    return redirect(url_for('settings.financing'))


@settings_bp.route('/settings/financing/<int:lender_id>/edit', methods=['POST'])
@login_required
def edit_financing_lender(lender_id):
    from app.core.models import FinancingLender
    org = g.current_org
    lender = FinancingLender.query.filter_by(id=lender_id, organization_id=org.id).first_or_404()
    form = FinancingLenderForm()

    if form.validate_on_submit():
        lender.name = form.name.data
        lender.url = form.url.data
        lender.description = form.description.data
        if form.logo.data:
            try:
                lender.logo_url = save_image_upload(form.logo.data, 'financing', org.id)
            except UploadError as e:
                flash(str(e), "danger")
                return redirect(url_for('settings.financing'))
        elif request.form.get('remove_logo'):
            lender.logo_url = None
        db.session.commit()
        flash("Lender updated.", "success")
    else:
        _flash_form_errors(form)

    return redirect(url_for('settings.financing'))


@settings_bp.route('/settings/financing/<int:lender_id>/delete', methods=['POST'])
@login_required
def delete_financing_lender(lender_id):
    from app.core.models import FinancingLender
    org = g.current_org
    lender = FinancingLender.query.filter_by(id=lender_id, organization_id=org.id).first_or_404()
    db.session.delete(lender)
    db.session.commit()
    flash("Lender removed.", "success")
    return redirect(url_for('settings.financing'))


@settings_bp.route('/settings/financing/<int:lender_id>/toggle-active', methods=['POST'])
@login_required
def toggle_financing_active(lender_id):
    """AJAX: flip a single lender's active flag from the list."""
    from app.core.models import FinancingLender
    lender = FinancingLender.query.filter_by(id=lender_id, organization_id=g.current_org.id).first()
    if not lender:
        return jsonify({'error': 'Lender not found'}), 404
    lender.is_active = not lender.is_active
    db.session.commit()
    return jsonify({'id': lender.id, 'is_active': lender.is_active})


@settings_bp.route('/settings/financing/<int:lender_id>/toggle-preferred', methods=['POST'])
@login_required
def toggle_financing_preferred(lender_id):
    """AJAX: exclusive "preferred" flag - at most one per org. Clicking the
    already-preferred lender clears it back to "none chosen" (valid - CTAs
    then fall back to the /financing page); clicking any other one clears
    every other lender's flag first, same clear-others-then-set convention
    as purchasing.set_primary_vendor_manufacturer."""
    from app.core.models import FinancingLender
    org_id = g.current_org.id
    lender = FinancingLender.query.filter_by(id=lender_id, organization_id=org_id).first()
    if not lender:
        return jsonify({'error': 'Lender not found'}), 404

    if lender.is_preferred:
        lender.is_preferred = False
    else:
        for other in FinancingLender.query.filter_by(organization_id=org_id).all():
            other.is_preferred = (other.id == lender.id)
    db.session.commit()
    return jsonify({'id': lender.id, 'is_preferred': lender.is_preferred})


@settings_bp.route('/settings/financing/<int:lender_id>/move/<direction>', methods=['POST'])
@login_required
def move_financing_lender(lender_id, direction):
    from app.core.models import FinancingLender
    org = g.current_org
    lender = FinancingLender.query.filter_by(id=lender_id, organization_id=org.id).first_or_404()

    items = (FinancingLender.query.filter_by(organization_id=org.id)
             .order_by(FinancingLender.sort_order, FinancingLender.id).all())
    idx = next((i for i, l in enumerate(items) if l.id == lender.id), None)
    if idx is None:
        return redirect(url_for('settings.financing'))

    swap_idx = idx - 1 if direction == 'up' else idx + 1 if direction == 'down' else None
    if swap_idx is not None and 0 <= swap_idx < len(items):
        other = items[swap_idx]
        lender.sort_order, other.sort_order = other.sort_order, lender.sort_order
        db.session.commit()

    return redirect(url_for('settings.financing'))


# ====== HOURS OF OPERATION ======

_DAYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']
_DAY_LABELS = {
    'mon': 'Monday', 'tue': 'Tuesday', 'wed': 'Wednesday', 'thu': 'Thursday',
    'fri': 'Friday', 'sat': 'Saturday', 'sun': 'Sunday',
}


_MONTH_NAMES = [
    (1, 'January'), (2, 'February'), (3, 'March'), (4, 'April'),
    (5, 'May'), (6, 'June'), (7, 'July'), (8, 'August'),
    (9, 'September'), (10, 'October'), (11, 'November'), (12, 'December'),
]


def _build_schedule_from_form(form):
    schedule = {}
    for day in _DAYS:
        closed = bool(form.get(f'day_{day}_closed'))
        schedule[day] = {
            'closed': closed,
            'open': None if closed else (form.get(f'day_{day}_open', '').strip() or None),
            'close': None if closed else (form.get(f'day_{day}_close', '').strip() or None),
        }
    return schedule


def _parse_auto_range_from_form(form):
    """Returns (start_month, start_day, end_month, end_day, error) - all four
    None (no error) if the "automatically switch" checkbox is off."""
    if not form.get('use_auto_range'):
        return None, None, None, None, None
    try:
        start_month = int(form.get('auto_start_month'))
        start_day = int(form.get('auto_start_day'))
        end_month = int(form.get('auto_end_month'))
        end_day = int(form.get('auto_end_day'))
    except (TypeError, ValueError):
        return None, None, None, None, "Choose a start and end month/day for the automatic date range."
    import calendar
    if not (1 <= start_month <= 12 and 1 <= end_month <= 12):
        return None, None, None, None, "Invalid month in the automatic date range."
    if not (1 <= start_day <= calendar.monthrange(2023, start_month)[1]):
        return None, None, None, None, "Invalid start day for that month."
    if not (1 <= end_day <= calendar.monthrange(2023, end_month)[1]):
        return None, None, None, None, "Invalid end day for that month."
    return start_month, start_day, end_month, end_day, None


@settings_bp.route('/settings/hours', methods=['GET'])
@login_required
def hours_groups():
    from app.core.models import HoursGroup
    org = g.current_org
    if not org:
        flash("No organization context found.", "danger")
        return redirect(url_for('main.index'))

    groups = (HoursGroup.query.filter_by(organization_id=org.id)
              .order_by(HoursGroup.sort_order, HoursGroup.id).all())
    effective = HoursGroup.get_effective(org.id)
    month_names = dict(_MONTH_NAMES)
    return render_template('settings/hours_groups.html', groups=groups, days=_DAYS, day_labels=_DAY_LABELS,
                            effective=effective, month_names=month_names)


@settings_bp.route('/settings/hours/add', methods=['GET', 'POST'])
@login_required
def add_hours_group():
    from app.core.models import HoursGroup
    from sqlalchemy import func as sa_func
    org = g.current_org

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        if not name:
            flash("Give this hours group a name.", "danger")
            return redirect(url_for('settings.add_hours_group'))

        start_month, start_day, end_month, end_day, err = _parse_auto_range_from_form(request.form)
        if err:
            flash(err, "danger")
            return redirect(url_for('settings.add_hours_group'))

        is_first = db.session.query(HoursGroup.id).filter_by(organization_id=org.id).first() is None
        max_sort = db.session.query(sa_func.max(HoursGroup.sort_order)).filter_by(
            organization_id=org.id).scalar() or 0

        group = HoursGroup(
            organization_id=org.id,
            name=name,
            schedule=_build_schedule_from_form(request.form),
            is_active=is_first,
            sort_order=max_sort + 1,
            auto_start_month=start_month, auto_start_day=start_day,
            auto_end_month=end_month, auto_end_day=end_day,
        )
        db.session.add(group)
        db.session.commit()
        flash("Hours group added." + (" Set as active since it's your first group." if is_first else ""), "success")
        return redirect(url_for('settings.hours_groups'))

    return render_template('settings/hours_group_form.html', group=None, days=_DAYS, day_labels=_DAY_LABELS,
                            month_names=_MONTH_NAMES)


@settings_bp.route('/settings/hours/<int:group_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_hours_group(group_id):
    from app.core.models import HoursGroup
    org = g.current_org
    group = HoursGroup.query.filter_by(id=group_id, organization_id=org.id).first_or_404()

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        if not name:
            flash("Give this hours group a name.", "danger")
            return redirect(url_for('settings.edit_hours_group', group_id=group.id))

        start_month, start_day, end_month, end_day, err = _parse_auto_range_from_form(request.form)
        if err:
            flash(err, "danger")
            return redirect(url_for('settings.edit_hours_group', group_id=group.id))

        group.name = name
        group.schedule = _build_schedule_from_form(request.form)
        group.auto_start_month, group.auto_start_day = start_month, start_day
        group.auto_end_month, group.auto_end_day = end_month, end_day
        db.session.commit()
        flash("Hours group updated.", "success")
        return redirect(url_for('settings.hours_groups'))

    return render_template('settings/hours_group_form.html', group=group, days=_DAYS, day_labels=_DAY_LABELS,
                            month_names=_MONTH_NAMES)


@settings_bp.route('/settings/hours/<int:group_id>/delete', methods=['POST'])
@login_required
def delete_hours_group(group_id):
    from app.core.models import HoursGroup
    org = g.current_org
    group = HoursGroup.query.filter_by(id=group_id, organization_id=org.id).first_or_404()

    if group.is_active:
        flash("Set another group active before deleting this one.", "danger")
        return redirect(url_for('settings.hours_groups'))

    db.session.delete(group)
    db.session.commit()
    flash("Hours group removed.", "success")
    return redirect(url_for('settings.hours_groups'))


@settings_bp.route('/settings/hours/<int:group_id>/set-active', methods=['POST'])
@login_required
def set_active_hours_group(group_id):
    from app.core.models import HoursGroup
    org = g.current_org
    group = HoursGroup.query.filter_by(id=group_id, organization_id=org.id).first_or_404()

    HoursGroup.query.filter_by(organization_id=org.id).update({HoursGroup.is_active: False})
    group.is_active = True
    db.session.commit()
    flash(f'"{group.name}" is now your active hours.', "success")
    return redirect(url_for('settings.hours_groups'))
