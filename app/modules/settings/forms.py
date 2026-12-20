from flask_wtf import FlaskForm
from wtforms import StringField, BooleanField, SelectField, SubmitField, TextAreaField, PasswordField, DecimalField
from wtforms.validators import DataRequired, InputRequired, Email, Length, NumberRange, Optional
from flask_wtf.file import FileField, FileAllowed

class OrganizationSettingsForm(FlaskForm):
    primary_color = StringField('Primary Theme Color', validators=[DataRequired()], description="Hex code (e.g. #DC2626)")
    company_logo = FileField('Company Logo', validators=[FileAllowed(['jpg', 'jpeg', 'png', 'webp', 'gif'], 'Images only!')])

    slug = StringField('SaaS Subdomain Slug', description="Unique ID for your website URL (e.g. 'dealername').")
    custom_domain = StringField('Custom Domain', description="Optional: Use your own domain (e.g. 'bobsmowers.com'). Leave blank to use subdomain only.")
    
    ari_dealer_id = StringField('ARI Dealer ID')

    # Point of Sale / Service defaults
    default_tax_rate = DecimalField('Default Sales Tax %', validators=[Optional(), NumberRange(min=0, max=100)], places=3)
    default_labor_rate = DecimalField('Shop Labor Rate ($/hr)', validators=[Optional(), NumberRange(min=0)], places=2)

    # QuickBooks export - account names used on every exported invoice/item line.
    qb_income_account = StringField('QuickBooks Income Account', validators=[Optional()])
    qb_ar_account = StringField('QuickBooks Accounts Receivable Account', validators=[Optional()])

    facebook_page_id = StringField('Facebook Page ID')
    facebook_access_token = StringField('Facebook Access Token')

    # Hero Customization
    hero_title = StringField('Hero Title', description="Main headline on the homepage")
    hero_tagline = StringField('Hero Tagline', description="Sub-headline below the title")
    footer_tagline = StringField('Footer Tagline', description="Short line shown under your name in the site footer")

    # Brands Customization
    brand_logo_1 = FileField('Brand Logo 1', validators=[FileAllowed(['jpg', 'jpeg', 'png', 'webp', 'gif'], 'Images only!')])
    brand_logo_2 = FileField('Brand Logo 2', validators=[FileAllowed(['jpg', 'jpeg', 'png', 'webp', 'gif'], 'Images only!')])
    brand_logo_3 = FileField('Brand Logo 3', validators=[FileAllowed(['jpg', 'jpeg', 'png', 'webp', 'gif'], 'Images only!')])
    brand_logo_4 = FileField('Brand Logo 4', validators=[FileAllowed(['jpg', 'jpeg', 'png', 'webp', 'gif'], 'Images only!')])
    brand_logo_5 = FileField('Brand Logo 5', validators=[FileAllowed(['jpg', 'jpeg', 'png', 'webp', 'gif'], 'Images only!')])
    brand_logo_6 = FileField('Brand Logo 6', validators=[FileAllowed(['jpg', 'jpeg', 'png', 'webp', 'gif'], 'Images only!')])
    brand_logo_7 = FileField('Brand Logo 7', validators=[FileAllowed(['jpg', 'jpeg', 'png', 'webp', 'gif'], 'Images only!')])
    brand_logo_8 = FileField('Brand Logo 8', validators=[FileAllowed(['jpg', 'jpeg', 'png', 'webp', 'gif'], 'Images only!')])
    # Slots 9-16 are hidden by default in the template and revealed one at a
    # time via "Add Another Brand" - pre-declared here (rather than a
    # genuinely unbounded add-any-number-of-slots model) so the existing
    # fixed-field save/validate flow in routes.py needs no restructuring.
    brand_logo_9 = FileField('Brand Logo 9', validators=[FileAllowed(['jpg', 'jpeg', 'png', 'webp', 'gif'], 'Images only!')])
    brand_logo_10 = FileField('Brand Logo 10', validators=[FileAllowed(['jpg', 'jpeg', 'png', 'webp', 'gif'], 'Images only!')])
    brand_logo_11 = FileField('Brand Logo 11', validators=[FileAllowed(['jpg', 'jpeg', 'png', 'webp', 'gif'], 'Images only!')])
    brand_logo_12 = FileField('Brand Logo 12', validators=[FileAllowed(['jpg', 'jpeg', 'png', 'webp', 'gif'], 'Images only!')])
    brand_logo_13 = FileField('Brand Logo 13', validators=[FileAllowed(['jpg', 'jpeg', 'png', 'webp', 'gif'], 'Images only!')])
    brand_logo_14 = FileField('Brand Logo 14', validators=[FileAllowed(['jpg', 'jpeg', 'png', 'webp', 'gif'], 'Images only!')])
    brand_logo_15 = FileField('Brand Logo 15', validators=[FileAllowed(['jpg', 'jpeg', 'png', 'webp', 'gif'], 'Images only!')])
    brand_logo_16 = FileField('Brand Logo 16', validators=[FileAllowed(['jpg', 'jpeg', 'png', 'webp', 'gif'], 'Images only!')])

    # Contact Customization
    contact_phone = StringField('Contact Phone')
    contact_email = StringField('Contact Email')
    contact_address = TextAreaField('Contact Address', description="Street address only - set your hours from the Hours of Operation page.")
    contact_text = TextAreaField('Contact Page Message', description="Message above contact details")

    # Social Media Links
    social_facebook = StringField('Facebook Profile URL', description="e.g. https://facebook.com/yourpage")
    social_instagram = StringField('Instagram Profile URL', description="e.g. https://instagram.com/yourprofile")
    social_twitter = StringField('Twitter/X Profile URL', description="e.g. https://twitter.com/yourhandle")
    social_linkedin = StringField('LinkedIn Company URL', description="e.g. https://linkedin.com/company/yourcompany")
    social_youtube = StringField('YouTube Channel URL', description="e.g. https://youtube.com/@yourchannel")
    social_bluesky = StringField('BlueSky Profile URL', description="e.g. https://bsky.app/profile/yourhandle.bsky.social")

    submit = SubmitField('Save Settings')

USER_ROLE_CHOICES = [('admin', 'Admin'), ('service_manager', 'Service Manager'), ('technician', 'Technician'), ('user', 'User')]


class AddUserForm(FlaskForm):
    username = StringField('Username', validators=[DataRequired()])
    email = StringField('Email Address', validators=[DataRequired(), Email()])
    password = PasswordField('Temporary Password', validators=[DataRequired(), Length(min=6)])
    role = SelectField('Role', choices=USER_ROLE_CHOICES, default='user')
    can_send_customer_comms = BooleanField('Can email customers directly (estimates/ticket updates)', default=False,
        description="Admins and Service Managers can always do this - use this to authorize an individual Technician too.")
    submit = SubmitField('Add User')

class EditUserForm(FlaskForm):
    email = StringField('Email Address', validators=[DataRequired(), Email()])
    role = SelectField('Role', choices=USER_ROLE_CHOICES)
    can_send_customer_comms = BooleanField('Can email customers directly (estimates/ticket updates)', default=False,
        description="Admins and Service Managers can always do this - use this to authorize an individual Technician too.")
    submit = SubmitField('Save Changes')

class MarkupTierForm(FlaskForm):
    # InputRequired (not DataRequired) - DataRequired treats a parsed value of
    # 0 as "empty" and rejects it, which broke entering a tier starting at $0.00.
    min_cost = DecimalField('Cost From ($)', places=2,
        validators=[InputRequired(message="Enter a starting cost - use 0 for your lowest tier."),
                    NumberRange(min=0, message="Cost From can't be negative.")],
        description="The low end of this cost range, e.g. 0 for your first tier.")
    max_cost = DecimalField('Cost To ($, blank = no upper limit)', places=2,
        validators=[Optional(), NumberRange(min=0, message="Cost To can't be negative.")],
        description="The high end of this range. Leave blank for \"and up\" (no ceiling).")
    markup_percent = DecimalField('Markup %', places=2,
        validators=[InputRequired(message="Enter a markup percent - use 0 for no markup."),
                    NumberRange(min=0, message="Markup % can't be negative.")],
        description="How much to mark up dealer cost in this range, e.g. 55 for 55%.")
    submit = SubmitField('Save Tier')

class ServiceForm(FlaskForm):
    name = StringField('Service Name', validators=[DataRequired(), Length(max=150)])
    price = DecimalField('Price ($, optional)', places=2,
        validators=[Optional(), NumberRange(min=0, message="Price can't be negative.")],
        description="Leave blank to hide pricing and just show the service name.")
    image = FileField('Image (optional)', validators=[FileAllowed(['jpg', 'jpeg', 'png', 'webp', 'gif'], 'Images only!')],
        description="Leave blank to use a generic icon for this service.")
    allow_web_scheduling = BooleanField('Allow Web Scheduling', default=False,
        description="Shows \"Request This Service\" instead of \"Call to Schedule\" on your site.")
    submit = SubmitField('Save Service')

class FinancingLenderForm(FlaskForm):
    name = StringField('Lender Name', validators=[DataRequired(), Length(max=150)])
    url = StringField('Application / Info Link', validators=[DataRequired(), Length(max=500)],
        description="Where customers go to apply, e.g. a prequalification link.")
    logo = FileField('Logo (optional)', validators=[FileAllowed(['jpg', 'jpeg', 'png', 'webp', 'gif'], 'Images only!')])
    description = TextAreaField('Notes (optional)', validators=[Optional(), Length(max=2000)],
        description="e.g. \"Best for purchases $20k and up\" - shown on the Financing page to help customers pick.")
    submit = SubmitField('Save Lender')
