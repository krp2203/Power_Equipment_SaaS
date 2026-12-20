from flask import Blueprint

qb_export_bp = Blueprint('qb_export', __name__, template_folder='templates')

from . import routes
