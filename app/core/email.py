"""
Email sending utilities for the application.
"""

from decimal import Decimal
from flask import render_template_string, current_app
from flask_mail import Mail, Message
from app.core.extensions import mail

def send_dealer_admin_notification(dealer_name, dealer_slug, custom_domain=None):
    """
    Send a notification to SaaS admin (ken@bentcrankshaft.com) with dealer setup details.

    Args:
        dealer_name (str): Name of the dealer
        dealer_slug (str): Dealer subdomain slug
        custom_domain (str, optional): Custom domain if provided
    """
    try:
        admin_email = "ken@bentcrankshaft.com"

        subject = f"New Dealer Created: {dealer_name}"

        # Build HTML email
        domain_section = ""
        if custom_domain:
            domain_section = f"""
            <h3>Custom Domain Setup Required ⚠️</h3>
            <p><strong>Custom Domain:</strong> {custom_domain}</p>
            <p>To complete setup, you'll need to:</p>
            <ol>
                <li><strong>Request SSL Certificate:</strong>
                    <code style="background: #f5f5f5; padding: 4px 8px; border-radius: 3px; display: block; margin: 10px 0;">
                    certbot certonly --standalone -d {custom_domain}
                    </code>
                </li>
                <li><strong>Add Nginx Config:</strong> Create server block in /etc/nginx/sites-enabled/ with:
                    <code style="background: #f5f5f5; padding: 4px 8px; border-radius: 3px; display: block; margin: 10px 0;">
                    server_name {custom_domain} www.{custom_domain};<br>
                    ssl_certificate /etc/letsencrypt/live/{custom_domain}/fullchain.pem;<br>
                    ssl_certificate_key /etc/letsencrypt/live/{custom_domain}/privkey.pem;
                    </code>
                </li>
                <li><strong>Reload Nginx:</strong>
                    <code style="background: #f5f5f5; padding: 4px 8px; border-radius: 3px; display: block; margin: 10px 0;">
                    nginx -t && systemctl reload nginx
                    </code>
                </li>
                <li><strong>Inform Dealer:</strong> They must point DNS:
                    <code style="background: #f5f5f5; padding: 4px 8px; border-radius: 3px; display: block; margin: 10px 0;">
                    {custom_domain} CNAME bentcrankshaft.com
                    </code>
                </li>
            </ol>
            """

        # Note: SaaS admins don't need credentials - they have access to all dealers via impersonation feature

        html_body = f"""
        <html>
            <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
                <div style="max-width: 600px; margin: 0 auto; padding: 20px;">
                    <h2 style="color: #2c3e50;">New Dealer Created ✨</h2>

                    <h3>Dealer Details</h3>
                    <p>
                        <strong>Name:</strong> {dealer_name}<br>
                        <strong>Slug:</strong> {dealer_slug}<br>
                        <strong>Subdomain:</strong> https://{dealer_slug}.bentcrankshaft.com<br>
                    </p>

                    {domain_section}

                    <h3>Next Steps Checklist</h3>
                    <ul>
                        <li>☐ Dealer receives welcome email with login instructions</li>
                        <li>☐ Dealer logs in and completes onboarding</li>
                        {f'<li>☐ Request SSL cert for {custom_domain}</li>' if custom_domain else ''}
                        {f'<li>☐ Add nginx config for {custom_domain}</li>' if custom_domain else ''}
                        {f'<li>☐ Dealer configures DNS for {custom_domain}</li>' if custom_domain else ''}
                        <li>☐ Verify all images and functionality working</li>
                    </ul>

                    <hr style="margin: 30px 0; border: none; border-top: 1px solid #ddd;">
                    <p style="color: #666; font-size: 12px;">
                        This is an automated notification. Do not reply to this email.
                    </p>
                </div>
            </body>
        </html>
        """

        text_body = f"""
New Dealer Created

Name: {dealer_name}
Slug: {dealer_slug}
Subdomain: https://{dealer_slug}.bentcrankshaft.com
{"Custom Domain: " + custom_domain if custom_domain else ""}

{f"CUSTOM DOMAIN SETUP REQUIRED:{domain_section.replace('<h3>', '').replace('</h3>', '').replace('<ol>', '').replace('</ol>', '').replace('<li>', '- ').replace('</li>', '').replace('<code>', '').replace('</code>', '').replace('<p>', '').replace('</p>', '').replace('<strong>', '').replace('</strong>', '')}" if custom_domain else ""}
        """

        msg = Message(
            subject=subject,
            recipients=[admin_email],
            html=html_body,
            body=text_body,
            sender=current_app.config.get('MAIL_SENDER', 'noreply@mail.bentcrankshaft.com')
        )

        mail.send(msg)
        print(f"✅ Admin notification sent to {admin_email}")
        return True

    except Exception as e:
        print(f"❌ Failed to send admin notification: {str(e)}")
        return False


def send_payment_received_notification(org, payment_id, setup_fee_cents, monthly_price_cents):
    """
    Send a notification to SaaS admin (ken@bentcrankshaft.com) when a dealer's
    card is successfully charged to start a paid plan - the only way the admin
    otherwise finds out is noticing the deposit in Square. Fires from
    billing_service.activate_subscription() right after it commits, for both
    the dealer self-service "Start My Plan" and the admin-initiated "Start
    Plan" paths (both call that same function).

    Args:
        org: the Organization that just activated.
        payment_id (str): Square payment ID for the initial charge, for reconciliation.
        setup_fee_cents (int): one-time setup fee charged today.
        monthly_price_cents (int): the org's recurring monthly price (also charged today,
            as the first month; billed again starting next cycle).
    """
    try:
        admin_email = "ken@bentcrankshaft.com"

        total_charged = (setup_fee_cents + monthly_price_cents) / 100
        setup_fee = setup_fee_cents / 100
        monthly_price = monthly_price_cents / 100

        subject = f"💰 Payment Received - {org.name} is now on a paid plan"

        html_body = f"""
        <html>
            <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
                <div style="max-width: 600px; margin: 0 auto; padding: 20px;">
                    <h2 style="color: #2c3e50;">Payment Received 💰</h2>

                    <h3>Dealer</h3>
                    <p>
                        <strong>Name:</strong> {org.name}<br>
                        <strong>Slug:</strong> {org.slug}<br>
                        <strong>Site:</strong> {org.public_base_url}<br>
                    </p>

                    <h3>Charge Details</h3>
                    <p>
                        <strong>Charged today:</strong> ${total_charged:,.2f} (${setup_fee:,.2f} setup fee + ${monthly_price:,.2f} first month)<br>
                        <strong>Recurring monthly:</strong> ${monthly_price:,.2f}, starting next billing cycle<br>
                        <strong>Square payment ID:</strong> {payment_id}<br>
                    </p>

                    <hr style="margin: 30px 0; border: none; border-top: 1px solid #ddd;">
                    <p style="color: #666; font-size: 12px;">
                        This is an automated notification. Do not reply to this email.
                    </p>
                </div>
            </body>
        </html>
        """

        text_body = f"""
Payment Received

Dealer: {org.name}
Slug: {org.slug}
Site: {org.public_base_url}

Charged today: ${total_charged:,.2f} (${setup_fee:,.2f} setup fee + ${monthly_price:,.2f} first month)
Recurring monthly: ${monthly_price:,.2f}, starting next billing cycle
Square payment ID: {payment_id}
        """

        msg = Message(
            subject=subject,
            recipients=[admin_email],
            html=html_body,
            body=text_body,
            sender=current_app.config.get('MAIL_SENDER', 'noreply@mail.bentcrankshaft.com')
        )

        mail.send(msg)
        print(f"✅ Payment notification sent to {admin_email}")
        return True

    except Exception as e:
        print(f"❌ Failed to send payment notification: {str(e)}")
        return False


def send_welcome_email(dealer_name, dealer_email, username, dealer_slug=None, temp_password=None, custom_domain=None, setup_url=None, is_resend=False):
    """
    Send a welcome email to a new dealer.

    Args:
        dealer_name (str): Name of the organization/dealer
        dealer_email (str): Email address of the dealer contact
        username (str): Username for login
        dealer_slug (str, optional): Dealer subdomain slug (e.g., 'kens-mowers')
        temp_password (str, optional): Temporary password if one was generated.
            Mutually exclusive with setup_url in practice - a caller passing
            setup_url has no real password to relay at all.
        setup_url (str, optional): One-time link (auth.setup_account_token)
            letting the dealer create their own password instead of being
            handed a temp_password - the preferred path whenever we have an
            email to send it to (see super_admin.add_tenant).
        is_resend (bool): True when this is super_admin.reset_and_resend
            re-issuing a setup_url for an EXISTING dealer account, not a
            brand-new one - only changes the subject/heading/intro wording
            so it doesn't tell an existing dealer their account was "just
            created."
    """
    try:
        # Get master organization contact info
        from app.core.models import Organization
        master_org = Organization.query.filter_by(slug='pes').first()
        support_email = "customerservice@bentcrankshaft.com"
        support_phone = "(571) 238-8645"

        if master_org and master_org.theme_config:
            support_email = master_org.theme_config.get('contact_email', support_email)
            support_phone = master_org.theme_config.get('contact_phone', support_phone)

        subject = (
            f"Reset Your Dealer Account Password - {dealer_name}" if is_resend else
            f"Welcome to Power Equipment SaaS - {dealer_name}"
        )

        # Build login URL
        if dealer_slug:
            login_url = f"https://{dealer_slug}.bentcrankshaft.com/auth/login"
        else:
            login_url = "https://bentcrankshaft.com/auth/login"

        # Create HTML email body
        if setup_url:
            password_note = "<p>For security, you'll create your own password using the button below.</p>"
        elif temp_password:
            password_note = f"""
            <p><strong>Temporary Password:</strong> <code>{temp_password}</code></p>
            <p>Please change this password after your first login in your profile settings.</p>
            """
        else:
            password_note = "<p>You can now log in with your username and password.</p>"

        # Set-password CTA (only when there's no temp password to hand
        # over at all - see setup_account_token in app/modules/auth/routes.py)
        setup_cta_section = ""
        if setup_url:
            setup_cta_section = f"""
            <p style="text-align: center; margin: 30px 0;">
                <a href="{setup_url}" style="display:inline-block;background:#2563eb;color:#fff;text-decoration:none;padding:12px 24px;border-radius:6px;font-weight:bold;">Set Your Password</a>
            </p>
            <p style="color: #666; font-size: 13px;">This link can only be used once, to set your initial password. If the button doesn't work, copy and paste this URL into your browser:<br>
                <a href="{setup_url}">{setup_url}</a>
            </p>
            """

        first_next_step = (
            f'<li><strong>Set your password</strong> using the button above, then log in at <a href="{login_url}">{login_url}</a></li>'
            if setup_url else
            f'<li><strong>Log in</strong> to your account at <a href="{login_url}">{login_url}</a></li>'
        )

        # Custom domain section
        custom_domain_section = ""
        if custom_domain:
            custom_domain_section = f"""
            <h3>Custom Domain Setup 🌐</h3>
            <p>You've chosen to use your own domain: <strong>{custom_domain}</strong></p>
            <p>To activate it, please point your domain DNS to our servers using one of these methods:</p>
            <div style="background: #f9f9f9; padding: 15px; border-left: 4px solid #2563EB; margin: 15px 0; border-radius: 3px;">
                <p><strong>Option 1 (Recommended): CNAME Record</strong></p>
                <p>If your domain registrar supports CNAME records:</p>
                <code style="background: #fff; padding: 8px; border-radius: 3px; display: block; margin: 10px 0; font-family: monospace;">
                Host: (leave blank or @)<br>
                Type: CNAME<br>
                Value: bentcrankshaft.com
                </code>
            </div>
            <div style="background: #f9f9f9; padding: 15px; border-left: 4px solid #2563EB; margin: 15px 0; border-radius: 3px;">
                <p><strong>Option 2: A Record</strong></p>
                <p>If CNAME is not available, ask our support team for the server IP address:</p>
                <code style="background: #fff; padding: 8px; border-radius: 3px; display: block; margin: 10px 0; font-family: monospace;">
                Host: (leave blank or @)<br>
                Type: A<br>
                Value: (contact support for IP)
                </code>
            </div>
            <p><strong>After updating DNS:</strong></p>
            <ol>
                <li>DNS changes can take 15-48 hours to propagate worldwide</li>
                <li>You'll receive a confirmation email once we detect your domain is properly configured</li>
                <li>Once active, your site will be available at https://{custom_domain}</li>
            </ol>
            <p style="color: #666; font-size: 13px;">
                <strong>Need help with DNS?</strong> Contact {support_email} and we'll assist you.
            </p>
            """

        html_body = f"""
        <html>
            <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
                <div style="max-width: 600px; margin: 0 auto; padding: 20px;">
                    <h2 style="color: #2c3e50;">{"Password Reset for Your Dealer Account" if is_resend else "Welcome to Power Equipment Dealer Portal! 🎉"}</h2>

                    <p>Hi {dealer_name},</p>

                    <p>{"A new one-time link has been generated for your account below." if is_resend else "Your dealer account has been successfully created! We're excited to have you on board."}</p>

                    <h3>Your Login Information</h3>
                    <p>
                        <strong>Username:</strong> <code style="background: #f5f5f5; padding: 2px 6px; border-radius: 3px;">{username}</code><br>
                        {password_note}
                    </p>
                    {setup_cta_section}

                    <h3>Your Website Address</h3>
                    <p>Your site is immediately available at:</p>
                    <p style="font-size: 16px;"><strong><a href="{login_url}">{login_url}</a></strong></p>
                    {custom_domain_section}

                    <h3>Getting Started</h3>
                    <p>Once you log in, you'll be guided through our onboarding wizard where you can:</p>
                    <ul>
                        <li>Upload your company logo</li>
                        <li>Customize your website theme colors</li>
                        <li>Set up your contact information</li>
                        <li>Configure your inventory settings</li>
                    </ul>

                    <h3>Next Steps</h3>
                    <ol>
                        {first_next_step}
                        <li><strong>Complete onboarding</strong> - Takes about 5 minutes</li>
                        {f'<li><strong>Configure your domain</strong> - Follow the DNS instructions above</li>' if custom_domain else ''}
                        <li><strong>Explore your dashboard</strong> - Add inventory, manage parts, and more</li>
                    </ol>

                    <h3>Need Help?</h3>
                    <p>If you have any questions or need assistance, please don't hesitate to reach out:</p>
                    <ul>
                        <li>Email: <a href="mailto:{support_email}">{support_email}</a></li>
                        <li>Phone: <a href="tel:{support_phone.replace(' ', '').replace('(', '').replace(')', '').replace('-', '')}">{support_phone}</a></li>
                    </ul>

                    <hr style="margin: 30px 0; border: none; border-top: 1px solid #ddd;">

                    <p style="color: #666; font-size: 12px;">
                        This is an automated email. Please do not reply directly to this message.
                    </p>
                </div>
            </body>
        </html>
        """

        # Create plain text version
        text_body = f"""
{"Password Reset for Your Dealer Account" if is_resend else "Welcome to Power Equipment Dealer Portal!"}

Hi {dealer_name},

{"A new one-time link has been generated for your account below." if is_resend else "Your dealer account has been successfully created! We're excited to have you on board."}

Your Login Information:
- Username: {username}
{f'- Temporary Password: {temp_password}' if temp_password else ''}
{f'- Set your password (one-time link): {setup_url}' if setup_url else ''}
- Login URL: {login_url}

Getting Started:
Once you log in, you'll be guided through our onboarding wizard where you can:
- Upload your company logo
- Customize your website theme colors
- Set up your contact information
- Configure your inventory settings

Need Help?
- Email: {support_email}
- Phone: {support_phone}

This is an automated email. Please do not reply directly to this message.
        """

        # Create and send message
        # CC master dealer on all welcome emails
        cc_list = []
        if support_email and support_email != dealer_email:
            cc_list.append(support_email)

        msg = Message(
            subject=subject,
            recipients=[dealer_email],
            cc=cc_list,
            html=html_body,
            body=text_body,
            sender=current_app.config.get('MAIL_SENDER', 'noreply@mail.bentcrankshaft.com'),
            # This email can now carry a signed, one-time auth link
            # (setup_url) - Mailgun's click-tracking rewrite is exactly
            # what broke password-reset links before this header was
            # added there (see send_password_reset_email below), so it
            # needs the same protection here.
            extra_headers={'X-Mailgun-Track-Clicks': 'no'}
        )

        mail.send(msg)
        cc_info = f" (CC: {', '.join(cc_list)})" if cc_list else ""
        print(f"✅ Welcome email sent to {dealer_email}{cc_info}")
        return True

    except Exception as e:
        print(f"❌ Failed to send welcome email to {dealer_email}: {str(e)}")
        return False


def send_quote_request_email(org, quote_request, recipient_email):
    """
    Emails a dealer a customer's "request a quote" submission - a list of
    part numbers + quantities from the public Parts page, a single
    equipment model from a manufacturer catalog/brand page, or a rental
    inquiry from the public Rentals page. Wording (subject, heading, column
    labels, footer) adapts to which, since parts, equipment, and rentals
    are separate departments at some dealers.
    """
    noun = {'equipment': 'Equipment', 'rental': 'Rental'}.get(quote_request.request_type, 'Parts')
    item_col_label = {'equipment': 'Model', 'rental': 'Item'}.get(quote_request.request_type, 'Part #')
    source_line = {
        'equipment': f"Submitted via {org.name}'s manufacturer catalog page.",
        'rental': f"Submitted via {org.name}'s Rentals page.",
    }.get(quote_request.request_type, f"Submitted via {org.name}'s Parts page.")

    try:
        rows_html = "".join(
            f"<tr><td style='padding:4px 8px;border-bottom:1px solid #eee;font-family:monospace;'>{item.part_number}</td>"
            f"<td style='padding:4px 8px;border-bottom:1px solid #eee;'>{item.description or ''}</td>"
            f"<td style='padding:4px 8px;border-bottom:1px solid #eee;text-align:center;'>{item.quantity}</td></tr>"
            for item in quote_request.items
        )
        rows_text = "\n".join(
            f"  {item.quantity}x  {item.part_number}  {item.description or ''}"
            for item in quote_request.items
        )

        html_body = f"""
        <html>
            <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
                <div style="max-width: 600px; margin: 0 auto; padding: 20px;">
                    <h2 style="color: #2c3e50;">New {noun} Quote Request</h2>
                    <p>
                        <strong>From:</strong> {quote_request.customer_name}<br>
                        {f"<strong>Email:</strong> {quote_request.customer_email}<br>" if quote_request.customer_email else ""}
                        {f"<strong>Phone:</strong> {quote_request.customer_phone}<br>" if quote_request.customer_phone else ""}
                    </p>
                    {f'<p><strong>Notes:</strong><br>{quote_request.notes}</p>' if quote_request.notes else ''}
                    <table style="border-collapse: collapse; width: 100%; margin-top: 12px;">
                        <thead>
                            <tr style="background:#f5f5f5;">
                                <th style="padding:4px 8px;text-align:left;">{item_col_label}</th>
                                <th style="padding:4px 8px;text-align:left;">Description</th>
                                <th style="padding:4px 8px;text-align:center;">Qty</th>
                            </tr>
                        </thead>
                        <tbody>{rows_html}</tbody>
                    </table>
                    <hr style="margin: 30px 0; border: none; border-top: 1px solid #ddd;">
                    <p style="color: #666; font-size: 12px;">
                        {source_line} Reply to this email to reach the customer directly.
                    </p>
                </div>
            </body>
        </html>
        """

        text_body = f"""New {noun} Quote Request

From: {quote_request.customer_name}
{"Email: " + quote_request.customer_email if quote_request.customer_email else ""}
{"Phone: " + quote_request.customer_phone if quote_request.customer_phone else ""}
{"Notes: " + quote_request.notes if quote_request.notes else ""}

{rows_text}

{source_line}
        """

        msg = Message(
            subject=f"{noun} Quote Request from {quote_request.customer_name}",
            recipients=[recipient_email],
            html=html_body,
            body=text_body,
            sender=current_app.config.get('MAIL_SENDER', 'noreply@mail.bentcrankshaft.com'),
            reply_to=quote_request.customer_email or None,
        )
        mail.send(msg)
        print(f"✅ Quote request email sent to {recipient_email}")
        return True
    except Exception as e:
        print(f"❌ Failed to send quote request email: {str(e)}")
        return False


def send_admin_alert(subject, message):
    """
    Send a plain-text operational alert to the SaaS admin (ken@bentcrankshaft.com) -
    for infrastructure conditions (a stuck worker, a growing task backlog, etc.)
    that need a human to look, not a dealer-facing notification.

    Args:
        subject (str): Short summary, e.g. "Celery queue backlog: 87 tasks pending"
        message (str): Plain-text body with the detail.
    """
    try:
        admin_email = "ken@bentcrankshaft.com"
        msg = Message(
            subject=f"[Power Equipment SaaS] {subject}",
            recipients=[admin_email],
            body=message,
            sender=current_app.config.get('MAIL_SENDER', 'noreply@mail.bentcrankshaft.com')
        )
        mail.send(msg)
        print(f"✅ Admin alert sent to {admin_email}: {subject}")
        return True
    except Exception as e:
        print(f"❌ Failed to send admin alert ({subject}): {str(e)}")
        return False


def send_password_reset_email(user, reset_url, org_name=None):
    """
    Emails a user a link to set a new password. Used both for a dealer
    admin resetting one of their own staff's password from Settings > Users,
    and could equally serve a future self-service "forgot password" flow -
    the link itself (app/modules/auth/routes.py's reset_password_token route)
    doesn't care who triggered it, only that the signed token is valid and
    unexpired.

    Args:
        user: User instance (needs .email, .username)
        reset_url (str): Fully-qualified link to the reset-password page
        org_name (str, optional): Dealer name, for a friendlier subject/greeting
    """
    try:
        subject = f"Reset your password" + (f" - {org_name}" if org_name else "")

        html_body = f"""
        <html>
            <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
                <div style="max-width: 500px; margin: 0 auto; padding: 20px;">
                    <h2 style="color: #2c3e50;">Reset Your Password</h2>
                    <p>Hi {user.username},</p>
                    <p>{"An administrator at " + org_name + " has" if org_name else "A request has been made to"} reset the password for your account.</p>
                    <p style="text-align: center; margin: 30px 0;">
                        <a href="{reset_url}" style="display:inline-block;background:#2563eb;color:#fff;text-decoration:none;padding:12px 24px;border-radius:6px;font-weight:bold;">Set a New Password</a>
                    </p>
                    <p style="color: #666; font-size: 13px;">This link expires in 24 hours. If you weren't expecting this, you can safely ignore this email - your password won't change unless you click the link above and set a new one.</p>
                    <p style="color: #666; font-size: 13px;">If the button doesn't work, copy and paste this URL into your browser:<br>
                        <a href="{reset_url}">{reset_url}</a>
                    </p>
                    <hr style="margin: 30px 0; border: none; border-top: 1px solid #ddd;">
                    <p style="color: #666; font-size: 12px;">
                        This is an automated email. Please do not reply directly to this message.
                    </p>
                </div>
            </body>
        </html>
        """

        text_body = f"""Reset Your Password

Hi {user.username},

{"An administrator at " + org_name + " has" if org_name else "A request has been made to"} reset the password for your account.

Set a new password here (expires in 24 hours):
{reset_url}

If you weren't expecting this, you can safely ignore this email.
        """

        msg = Message(
            subject=subject,
            recipients=[user.email],
            html=html_body,
            body=text_body,
            sender=current_app.config.get('MAIL_SENDER', 'noreply@mail.bentcrankshaft.com'),
            # Mailgun rewrites every link in the HTML body to a click.mailgun.org
            # tracking redirect by default - fine for marketing email, but a
            # real risk for a signed auth token: any lossy rewrite/decode along
            # that redirect chain corrupts the token and the link shows as
            # "invalid" (itsdangerous BadData) even though it was just clicked.
            extra_headers={'X-Mailgun-Track-Clicks': 'no'},
        )
        mail.send(msg)
        print(f"✅ Password reset email sent to {user.email}")
        return True
    except Exception as e:
        print(f"❌ Failed to send password reset email to {user.email}: {str(e)}")
        return False


def send_purchase_order_email(po, recipient_email, org):
    """
    Emails a formatted copy of a purchase order to a vendor (or anyone else
    the dealer wants to send it to) - same shape as send_invoice_email below,
    adapted for PO fields (vendor instead of customer, Ordered qty instead
    of line quantity, no tax/payment-options section).

    Args:
        po: PurchaseOrder instance (with line_items loaded)
        recipient_email (str): Where to send it
        org: Organization instance (for branding)
    """
    try:
        theme = org.theme_config or {}
        base_url = f"https://{org.slug}.bentcrankshaft.com" if org.slug else ""
        logo_url = theme.get('logo_url')
        if logo_url and logo_url.startswith('/'):
            logo_full_url = base_url + logo_url
        else:
            logo_full_url = logo_url

        base_sender = current_app.config.get('MAIL_SENDER', 'noreply@mail.bentcrankshaft.com')
        dealer_reply_to = theme.get('contact_email') or base_sender

        status_label = {
            'draft': 'DRAFT', 'ordered': 'ORDERED',
            'partially_received': 'PARTIALLY RECEIVED', 'received': 'RECEIVED',
        }.get(po.status, po.status.upper())
        status_color = {
            'draft': '#6b7280', 'ordered': '#2563eb',
            'partially_received': '#d97706', 'received': '#16a34a',
        }.get(po.status, '#6b7280')

        merch_subtotal = sum((li.unit_cost or 0) * li.quantity_ordered for li in po.line_items)
        total = merch_subtotal + (po.shipping_cost or 0)

        def _line_label(li):
            return f"{li.part_number} - {li.description}" if li.part_number else (li.description or '-')

        line_rows_html = ''.join(
            f"""<tr>
                <td style="padding:8px;border-bottom:1px solid #e5e7eb;">{_line_label(li)}</td>
                <td style="padding:8px;border-bottom:1px solid #e5e7eb;text-align:right;">{li.quantity_ordered}</td>
                <td style="padding:8px;border-bottom:1px solid #e5e7eb;text-align:right;">{'$%.2f' % li.unit_cost if li.unit_cost is not None else '-'}</td>
                <td style="padding:8px;border-bottom:1px solid #e5e7eb;text-align:right;">{'$%.2f' % ((li.unit_cost or 0) * li.quantity_ordered)}</td>
            </tr>"""
            for li in po.line_items
        )
        line_rows_text = '\n'.join(
            f"  {li.quantity_ordered}x {_line_label(li)} @ "
            f"{'$%.2f' % li.unit_cost if li.unit_cost is not None else 'N/A'} = "
            f"${(li.unit_cost or 0) * li.quantity_ordered:.2f}"
            for li in po.line_items
        )

        subject = f"Purchase Order #{po.po_number} from {org.name}"

        html_body = f"""
        <html>
            <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
                <div style="max-width: 650px; margin: 0 auto; padding: 20px;">
                    <div style="display:flex; justify-content:space-between; align-items:flex-start; margin-bottom:20px;">
                        <div>
                            {f'<img src="{logo_full_url}" style="max-height:50px;"><br>' if logo_full_url else ''}
                            <strong style="font-size:18px;">{org.name}</strong>
                        </div>
                        <div style="text-align:right;">
                            <h2 style="margin:0;">PURCHASE ORDER</h2>
                            <div style="color:#666;">#{po.po_number}</div>
                            <div style="color:#666;">{po.created_at.strftime('%B %d, %Y')}</div>
                            <span style="display:inline-block;margin-top:6px;padding:2px 10px;border-radius:4px;background:{status_color};color:#fff;font-size:12px;font-weight:bold;">{status_label}</span>
                        </div>
                    </div>

                    <p>Vendor: <strong>{po.vendor.name}</strong></p>

                    <table style="width:100%; border-collapse:collapse; margin:20px 0;">
                        <thead>
                            <tr style="background:#f9fafb;">
                                <th style="padding:8px;text-align:left;border-bottom:2px solid #e5e7eb;">Part / Description</th>
                                <th style="padding:8px;text-align:right;border-bottom:2px solid #e5e7eb;">Ordered</th>
                                <th style="padding:8px;text-align:right;border-bottom:2px solid #e5e7eb;">Unit Cost</th>
                                <th style="padding:8px;text-align:right;border-bottom:2px solid #e5e7eb;">Total</th>
                            </tr>
                        </thead>
                        <tbody>
                            {line_rows_html}
                        </tbody>
                    </table>

                    <div style="text-align:right; margin-bottom:20px;">
                        <div>Merchandise Subtotal: ${merch_subtotal:.2f}</div>
                        <div>Shipping / Freight: ${(po.shipping_cost or 0):.2f}</div>
                        <div style="font-size:18px; font-weight:bold; margin-top:6px;">Total: ${total:.2f}</div>
                    </div>

                    <hr style="margin: 30px 0; border: none; border-top: 1px solid #ddd;">
                    <p style="color: #666; font-size: 12px;">
                        This is an automated email from {org.name}. Please contact us directly with any questions.
                    </p>
                </div>
            </body>
        </html>
        """

        text_body = f"""
Purchase Order #{po.po_number} from {org.name}
{po.created_at.strftime('%B %d, %Y')} - {status_label}

Vendor: {po.vendor.name}

Items:
{line_rows_text}

Merchandise Subtotal: ${merch_subtotal:.2f}
Shipping / Freight: ${(po.shipping_cost or 0):.2f}
Total: ${total:.2f}

This is an automated email from {org.name}.
        """

        msg = Message(
            subject=subject,
            recipients=[recipient_email],
            html=html_body,
            body=text_body,
            sender=(org.name, base_sender),
            reply_to=dealer_reply_to,
        )
        mail.send(msg)
        print(f"✅ PO #{po.po_number} emailed to {recipient_email} (reply-to: {dealer_reply_to})")
        return True

    except Exception as e:
        print(f"❌ Failed to email PO #{po.po_number} to {recipient_email}: {str(e)}")
        return False


def send_test_email(recipient_email):
    """
    Send a simple test email to verify mail configuration.

    Args:
        recipient_email (str): Email address to send test to
    """
    try:
        msg = Message(
            subject="Test Email from Power Equipment SaaS",
            recipients=[recipient_email],
            body="This is a test email to verify your mail configuration is working.",
            html="<p>This is a test email to verify your mail configuration is working.</p>",
            sender=current_app.config.get('MAIL_SENDER', 'noreply@mail.bentcrankshaft.com')
        )

        mail.send(msg)
        print(f"✅ Test email sent to {recipient_email}")
        return True

    except Exception as e:
        print(f"❌ Failed to send test email to {recipient_email}: {str(e)}")
        return False


def send_invoice_email(invoice, recipient_email, org):
    """
    Emails a formatted copy of an invoice to a customer.

    Args:
        invoice: Invoice instance (with line_items loaded)
        recipient_email (str): Where to send it
        org: Organization instance (for branding)
    """
    try:
        theme = org.theme_config or {}
        # Images are referenced as hosted URLs on the dealer's own subdomain -
        # NOT attached. Attached images (a QR code especially) trip Gmail's
        # "content presents a potential security issue" filter.
        base_url = f"https://{org.slug}.bentcrankshaft.com" if org.slug else ""
        logo_url = theme.get('logo_url')
        if logo_url and logo_url.startswith('/'):
            logo_full_url = base_url + logo_url
        else:
            logo_full_url = logo_url

        # Emails are relayed through the master Mailgun account for deliverability, but each
        # dealer's own contact email is set as Reply-To so customer replies land with the
        # dealer, not with the SaaS operator. Falls back to the shared sender if a dealer
        # hasn't set a contact email yet.
        base_sender = current_app.config.get('MAIL_SENDER', 'noreply@mail.bentcrankshaft.com')
        dealer_reply_to = theme.get('contact_email') or base_sender

        status_label = {'paid': 'PAID', 'void': 'VOID'}.get(invoice.status, 'UNPAID')
        status_color = {'paid': '#16a34a', 'void': '#6b7280'}.get(invoice.status, '#d97706')

        line_rows_html = ''.join(
            f"""<tr>
                <td style="padding:8px;border-bottom:1px solid #e5e7eb;">{li.description}</td>
                <td style="padding:8px;border-bottom:1px solid #e5e7eb;text-align:right;">{li.quantity}</td>
                <td style="padding:8px;border-bottom:1px solid #e5e7eb;text-align:right;">${li.unit_price:.2f}</td>
                <td style="padding:8px;border-bottom:1px solid #e5e7eb;text-align:right;">${li.line_total:.2f}</td>
            </tr>"""
            for li in invoice.line_items
        )
        line_rows_text = '\n'.join(
            f"  {li.quantity}x {li.description} @ ${li.unit_price:.2f} = ${li.line_total:.2f}"
            for li in invoice.line_items
        )

        # Dealer-configured payment buttons / QR codes / notes.
        pay_opts = [
            o for o in (org.invoice_payment_options or [])
            if invoice.status != 'void' and (invoice.status != 'paid' or o.always_show)
        ]
        pay_html, pay_text = '', ''
        if pay_opts:
            blocks = []
            for o in pay_opts:
                if o.kind == 'link' and o.url:
                    blocks.append(
                        f'<a href="{o.url}" style="display:inline-block;background:#2563eb;color:#fff;'
                        f'text-decoration:none;padding:10px 18px;border-radius:6px;font-weight:bold;">{o.label}</a>')
                elif o.kind == 'qr' and o.image_url:
                    # Hosted image (dealer subdomain), not an attachment.
                    src = o.image_url if o.image_url.startswith('http') else base_url + o.image_url
                    # Also show the target as a link so there's a working path if the image is blocked.
                    caption = (f'<div style="font-size:11px;"><a href="{o.url}">{o.url}</a></div>'
                               if o.url else '')
                    blocks.append(
                        f'<div style="display:inline-block;text-align:center;margin-right:16px;vertical-align:top;">'
                        f'<div style="font-weight:bold;font-size:13px;">{o.label}</div>'
                        f'<img src="{src}" alt="{o.label}" width="130" height="130" style="width:130px;height:130px;">'
                        f'{caption}</div>')
                elif o.kind == 'text' and o.body_text:
                    body = o.body_text.replace('\n', '<br>')
                    blocks.append(f'<div style="margin:6px 0;"><strong>{o.label}</strong><br>{body}</div>')
            pay_html = (
                '<div style="margin:24px 0;padding-top:16px;border-top:1px solid #ddd;">'
                '<div style="color:#666;font-weight:bold;margin-bottom:10px;">Payment Options</div>'
                + ' '.join(blocks) + '</div>')
            pay_text = "\n\nPayment Options:\n" + "\n".join(
                f"  {o.label}: {o.url or o.body_text or 'see QR code'}" for o in pay_opts)

        # Service invoices carry the ticket's work-notes log.
        notes_html, notes_text = '', ''
        st = getattr(invoice, 'service_ticket', None)
        ordered = sorted((n for n in st.notes if not n.internal_only), key=lambda n: n.created_at) if st is not None else []
        if ordered:
            rows = ''.join(
                f'<div style="margin-bottom:8px;"><div style="color:#888;font-size:12px;">'
                f'{n.created_at.strftime("%b %d, %Y %I:%M %p")}</div>'
                f'<div>{(n.body or "").replace(chr(10), "<br>")}</div></div>'
                for n in ordered)
            notes_html = (
                '<div style="margin:24px 0;padding-top:16px;border-top:1px solid #ddd;">'
                '<div style="color:#666;font-weight:bold;margin-bottom:10px;">Work Notes</div>'
                + rows + '</div>')
            notes_text = "\n\nWork Notes:\n" + "\n".join(
                f"  [{n.created_at.strftime('%b %d, %Y %I:%M %p')}] {n.body or ''}" for n in ordered)

        subject = f"Invoice #{invoice.invoice_number} from {org.name}"

        html_body = f"""
        <html>
            <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
                <div style="max-width: 650px; margin: 0 auto; padding: 20px;">
                    <div style="display:flex; justify-content:space-between; align-items:flex-start; margin-bottom:20px;">
                        <div>
                            {f'<img src="{logo_full_url}" style="max-height:50px;"><br>' if logo_full_url else ''}
                            <strong style="font-size:18px;">{org.name}</strong>
                        </div>
                        <div style="text-align:right;">
                            <h2 style="margin:0;">INVOICE</h2>
                            <div style="color:#666;">#{invoice.invoice_number}</div>
                            <div style="color:#666;">{invoice.created_at.strftime('%B %d, %Y')}</div>
                            <span style="display:inline-block;margin-top:6px;padding:2px 10px;border-radius:4px;background:{status_color};color:#fff;font-size:12px;font-weight:bold;">{status_label}</span>
                        </div>
                    </div>

                    <p>Hi {invoice.bill_to_name or 'there'},</p>
                    <p>{"Thank you for your payment! Here's a copy of your paid invoice." if invoice.status == 'paid' else "Please find your invoice details below."}</p>

                    <table style="width:100%; border-collapse:collapse; margin:20px 0;">
                        <thead>
                            <tr style="background:#f9fafb;">
                                <th style="padding:8px;text-align:left;border-bottom:2px solid #e5e7eb;">Description</th>
                                <th style="padding:8px;text-align:right;border-bottom:2px solid #e5e7eb;">Qty</th>
                                <th style="padding:8px;text-align:right;border-bottom:2px solid #e5e7eb;">Price</th>
                                <th style="padding:8px;text-align:right;border-bottom:2px solid #e5e7eb;">Total</th>
                            </tr>
                        </thead>
                        <tbody>
                            {line_rows_html}
                        </tbody>
                    </table>

                    <div style="text-align:right; margin-bottom:20px;">
                        <div>Subtotal: ${invoice.subtotal:.2f}</div>
                        <div>Tax ({invoice.tax_rate}%): ${invoice.tax_amount:.2f}</div>
                        <div style="font-size:18px; font-weight:bold; margin-top:6px;">Total: ${invoice.total:.2f}</div>
                    </div>

                    {notes_html}
                    {pay_html}

                    <hr style="margin: 30px 0; border: none; border-top: 1px solid #ddd;">
                    <p style="color: #666; font-size: 12px;">
                        This is an automated email from {org.name}. Please contact us directly with any questions.
                    </p>
                </div>
            </body>
        </html>
        """

        text_body = f"""
Invoice #{invoice.invoice_number} from {org.name}
{invoice.created_at.strftime('%B %d, %Y')} - {status_label}

Bill To: {invoice.bill_to_name or ''}

Items:
{line_rows_text}

Subtotal: ${invoice.subtotal:.2f}
Tax ({invoice.tax_rate}%): ${invoice.tax_amount:.2f}
Total: ${invoice.total:.2f}{notes_text}{pay_text}

This is an automated email from {org.name}.
        """

        msg = Message(
            subject=subject,
            recipients=[recipient_email],
            html=html_body,
            body=text_body,
            sender=(org.name, base_sender),
            reply_to=dealer_reply_to,
        )
        mail.send(msg)
        print(f"✅ Invoice #{invoice.invoice_number} emailed to {recipient_email} (reply-to: {dealer_reply_to})")
        return True

    except Exception as e:
        print(f"❌ Failed to email invoice #{invoice.invoice_number} to {recipient_email}: {str(e)}")
        return False


def send_service_ticket_email(ticket, recipient_email, org, kind='update'):
    """
    Emails a customer either an estimate (reported issue + current
    parts/labor as quoted so far) or a work-performed update (what's been
    done, repair by repair) for a service ticket. Follows the same inline
    HTML/text pattern as send_invoice_email - no "view online" link, no PDF,
    just a self-contained email, relayed through the master Mailgun account
    with the dealer's own contact email as Reply-To.

    Args:
        ticket: ServiceTicket instance
        recipient_email (str): where to send it
        org: Organization instance (for branding)
        kind (str): 'estimate' or 'update'
    """
    try:
        theme = org.theme_config or {}
        base_url = f"https://{org.slug}.bentcrankshaft.com" if org.slug else ""
        logo_url = theme.get('logo_url')
        logo_full_url = (base_url + logo_url) if (logo_url and logo_url.startswith('/')) else logo_url

        base_sender = current_app.config.get('MAIL_SENDER', 'noreply@mail.bentcrankshaft.com')
        dealer_reply_to = theme.get('contact_email') or base_sender

        customer_name = ticket.customer.name if ticket.customer else (ticket.unit.owner_name if ticket.unit else '')
        unit_desc = ''
        if ticket.unit:
            unit_desc = ' '.join(p for p in [ticket.unit.manufacturer, ticket.unit.model_number] if p)
            if ticket.unit.serial_number:
                unit_desc += f" (SN {ticket.unit.serial_number})"

        is_estimate = kind == 'estimate'
        heading = 'SERVICE ESTIMATE' if is_estimate else 'SERVICE UPDATE'
        subject = f"{'Estimate' if is_estimate else 'Service Update'} - Ticket #{ticket.id} from {org.name}"

        if is_estimate:
            # What's been quoted so far - uninvoiced, non-refused parts/labor
            # on the ticket. Must match the same filter new_service_invoice
            # actually invoices with, or the estimate quotes something
            # different from what Generate Invoice would actually bill.
            rows = [(p.description_at_time_of_use or p.part_number, p.quantity, p.cost_at_time_of_use)
                    for p in ticket.parts_used if not p.invoiced and not p.is_refused]
            rows += [(l.description or 'Labor', l.hours_spent, l.rate_at_time_of_log)
                     for l in ticket.labor_entries if not l.invoiced and not l.is_refused]
            body_html = ''.join(
                f'<tr><td style="padding:8px;border-bottom:1px solid #e5e7eb;">{desc}</td>'
                f'<td style="padding:8px;border-bottom:1px solid #e5e7eb;text-align:right;">{qty}</td>'
                f'<td style="padding:8px;border-bottom:1px solid #e5e7eb;text-align:right;">${(qty * rate):.2f}</td></tr>'
                for desc, qty, rate in rows
            )
            body_text = '\n'.join(f"  {qty}x {desc} = ${(qty * rate):.2f}" for desc, qty, rate in rows)
            total = sum((qty * rate for _desc, qty, rate in rows), Decimal('0'))
            intro = "Here's the current estimate for your service job."
        else:
            # What's actually been done - repair by repair.
            repairs = ticket.repairs or []
            body_html = ''.join(
                f'<div style="margin-bottom:14px;"><div style="font-weight:bold;">{r.name}'
                f'{" ✓" if r.completed_at else ""}</div>'
                f'<div>{(r.work_performed or "In progress - no notes yet.").replace(chr(10), "<br>")}</div></div>'
                for r in repairs
            ) or '<p>No repair details recorded yet.</p>'
            body_text = '\n\n'.join(
                f"{r.name}{' (completed)' if r.completed_at else ''}:\n{r.work_performed or 'In progress - no notes yet.'}"
                for r in repairs
            ) or 'No repair details recorded yet.'
            total = None
            intro = "Here's an update on your service job."

        visible_notes = sorted((n for n in ticket.notes if not n.internal_only), key=lambda n: n.created_at)
        notes_html, notes_text = '', ''
        if visible_notes:
            rows = ''.join(
                f'<div style="margin-bottom:8px;"><div style="color:#888;font-size:12px;">'
                f'{n.created_at.strftime("%b %d, %Y %I:%M %p")}</div>'
                f'<div>{(n.body or "").replace(chr(10), "<br>")}</div></div>'
                for n in visible_notes)
            notes_html = (
                '<div style="margin:24px 0;padding-top:16px;border-top:1px solid #ddd;">'
                '<div style="color:#666;font-weight:bold;margin-bottom:10px;">Notes</div>'
                + rows + '</div>')
            notes_text = "\n\nNotes:\n" + "\n".join(
                f"  [{n.created_at.strftime('%b %d, %Y %I:%M %p')}] {n.body or ''}" for n in visible_notes)

        html_body = f"""
        <html>
            <body style="font-family: Arial, sans-serif; line-height: 1.6; color: #333;">
                <div style="max-width: 650px; margin: 0 auto; padding: 20px;">
                    <div style="display:flex; justify-content:space-between; align-items:flex-start; margin-bottom:20px;">
                        <div>
                            {f'<img src="{logo_full_url}" style="max-height:50px;"><br>' if logo_full_url else ''}
                            <strong style="font-size:18px;">{org.name}</strong>
                        </div>
                        <div style="text-align:right;">
                            <h2 style="margin:0;">{heading}</h2>
                            <div style="color:#666;">Ticket #{ticket.id}{f' &mdash; {unit_desc}' if unit_desc else ''}</div>
                        </div>
                    </div>

                    <p>Hi {customer_name or 'there'},</p>
                    <p>{intro}</p>

                    {f'<p><strong>Reported issue:</strong> {ticket.reported_issue}</p>' if is_estimate and ticket.reported_issue else ''}

                    {'<table style="width:100%; border-collapse:collapse; margin:20px 0;"><tbody>' + body_html + '</tbody></table>' if is_estimate else body_html}

                    {f'<div style="text-align:right; font-size:18px; font-weight:bold; margin-bottom:20px;">Estimated Total: ${total:.2f}</div>' if total is not None else ''}

                    {notes_html}

                    <hr style="margin: 30px 0; border: none; border-top: 1px solid #ddd;">
                    <p style="color: #666; font-size: 12px;">
                        This is an automated email from {org.name}. Please contact us directly with any questions.
                    </p>
                </div>
            </body>
        </html>
        """

        text_body = f"""
{heading} - Ticket #{ticket.id}{f' - {unit_desc}' if unit_desc else ''}

{intro}
{f"Reported issue: {ticket.reported_issue}" if is_estimate and ticket.reported_issue else ''}

{body_text}
{f"Estimated Total: ${total:.2f}" if total is not None else ''}
{notes_text}

This is an automated email from {org.name}.
        """

        msg = Message(
            subject=subject,
            recipients=[recipient_email],
            html=html_body,
            body=text_body,
            sender=(org.name, base_sender),
            reply_to=dealer_reply_to,
        )
        mail.send(msg)
        print(f"✅ Service ticket #{ticket.id} {kind} emailed to {recipient_email} (reply-to: {dealer_reply_to})")
        return True

    except Exception as e:
        print(f"❌ Failed to email service ticket #{ticket.id} {kind} to {recipient_email}: {str(e)}")
        return False
