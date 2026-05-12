import logging
import os
from datetime import datetime
from functools import wraps

from flask import (
    Flask, render_template, redirect, url_for,
    request, flash, jsonify, session
)
from flask_login import (
    LoginManager, login_user, logout_user,
    login_required, current_user
)

from config import Config
from database.models import db, User, Deposit, Trade, BotConfig, PriceAlert
from payments.paypal_client import create_payment, execute_payment
from payments.stripe_client import create_checkout_session, retrieve_session, verify_webhook
from payments.crypto_deposits import get_deposit_info, verify_btc_transaction, usd_to_crypto
from bot.binance_client import get_client, get_symbol_price, get_klines, get_all_balances
from bot.strategies import get_indicators
from bot.trading_bot import get_market_overview
from binance.client import Client

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger(__name__)


def create_app():
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config.from_object(Config)

    db.init_app(app)

    login_manager = LoginManager()
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Debes iniciar sesión para acceder."

    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))

    from web.routes.auth import auth_bp
    from web.routes.dashboard import dashboard_bp
    from web.routes.payments import payments_bp
    from web.routes.bot import bot_bp
    from web.routes.api import api_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(payments_bp)
    app.register_blueprint(bot_bp)
    app.register_blueprint(api_bp, url_prefix="/api")

    with app.app_context():
        db.create_all()
        _create_admin_if_not_exists(app)

    return app


def _create_admin_if_not_exists(app):
    with app.app_context():
        admin = User.query.filter_by(email=Config.ADMIN_EMAIL).first()
        if not admin:
            admin = User(email=Config.ADMIN_EMAIL, is_admin=True)
            admin.set_password(Config.ADMIN_PASSWORD)
            db.session.add(admin)
            db.session.commit()
            logger.info("Usuario admin creado: %s", Config.ADMIN_EMAIL)
