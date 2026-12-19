from flask_wtf import FlaskForm
from wtforms import StringField, PasswordField, SubmitField, BooleanField
from wtforms.validators import DataRequired, Email, Length, EqualTo

class LoginForm(FlaskForm):
    username = StringField('Username', validators=[DataRequired()])
    password = PasswordField('Password', validators=[DataRequired()])
    submit = SubmitField('Login')


class ProfileForm(FlaskForm):
    first_name = StringField('First Name', validators=[Length(max=100)])
    last_name = StringField('Last Name', validators=[Length(max=100)])
    email = StringField('Email Address', validators=[Email(), Length(max=120)])
    submit_profile = SubmitField('Update Profile')

class ChangePasswordForm(FlaskForm):
    current_password = PasswordField('Current Password', validators=[DataRequired()])
    new_password = PasswordField('New Password', validators=[DataRequired(), Length(min=6, message="Password must be at least 6 characters.")])
    confirm_password = PasswordField('Confirm New Password', validators=[DataRequired(), EqualTo('new_password', message='Passwords must match.')])
    submit_password = SubmitField('Change Password')

class SetNewPasswordForm(FlaskForm):
    """Used from a password-reset email link - no current_password field,
    since possession of the (signed, time-limited) token IS the proof of
    authorization, unlike ChangePasswordForm's in-session self-service flow."""
    new_password = PasswordField('New Password', validators=[DataRequired(), Length(min=6, message="Password must be at least 6 characters.")])
    confirm_password = PasswordField('Confirm New Password', validators=[DataRequired(), EqualTo('new_password', message='Passwords must match.')])
    submit = SubmitField('Set New Password')

from app.core.models import User, Organization
from wtforms.validators import ValidationError

class SignupForm(FlaskForm):
    # Organization Details
    org_name = StringField('Business Name', validators=[DataRequired(), Length(min=2, max=100)])
    subdomain = StringField('Desired Subdomain', validators=[DataRequired(), Length(min=3, max=20)])
    custom_domain = StringField('Custom Domain (Optional)', validators=[Length(min=0, max=255)], description="e.g. bobsmowers.com")
    address = StringField('Business Address', validators=[DataRequired()])

    # Manager Details
    first_name = StringField('First Name', validators=[DataRequired()])
    last_name = StringField('Last Name', validators=[DataRequired()])
    email = StringField('Email Address', validators=[DataRequired(), Email()])
    password = PasswordField('Password', validators=[DataRequired(), Length(min=8)])
    confirm_password = PasswordField('Confirm Password', validators=[DataRequired(), EqualTo('password')])

    # Pre-checked, opt-out add-ons - every trial still gets everything by
    # default (so prospects don't under-select out of price-caution and
    # miss a feature they'd have loved), but they can see and uncheck one
    # they already know they don't want. Facebook isn't offered here at
    # all - still in development, one-site license only (see
    # billing_service.ADDON_MONTHLY_CENTS) - and marketing/ari have no
    # price, so there's no choice to make for those.
    want_pos = BooleanField('Point of Sale (+$49/mo) - sales, purchasing, service tickets', default=True)
    want_rental = BooleanField('Equipment Rentals (+$20/mo)', default=True)

    submit = SubmitField('Start Free Trial')

    def validate_subdomain(self, field):
        if Organization.query.filter_by(slug=field.data.lower()).first():
            raise ValidationError('This subdomain is already taken. Please choose another.')

    def validate_email(self, field):
        if User.query.filter_by(email=field.data.lower()).first():
            raise ValidationError('This email is already registered.')


