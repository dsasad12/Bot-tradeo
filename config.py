import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-key-change-in-production")
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL", "sqlite:///bot_tradeo.db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Dominio y HTTPS
    DOMAIN = os.getenv("DOMAIN", "localhost")
    USE_HTTPS = os.getenv("USE_HTTPS", "false").lower() == "true"
    SESSION_COOKIE_SECURE = USE_HTTPS
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    PREFERRED_URL_SCHEME = "https" if USE_HTTPS else "http"

    # Binance — cuenta del OPERADOR (la tuya).
    # Todo el trading ocurre desde esta única cuenta.
    # Los usuarios depositan vía PayPal/Stripe/Cripto y su saldo en BD
    # determina cuánto de tu Binance puede usar el bot en su nombre.
    BINANCE_API_KEY    = os.getenv("BINANCE_API_KEY", "")
    BINANCE_API_SECRET = os.getenv("BINANCE_API_SECRET", "")
    BINANCE_TESTNET    = os.getenv("BINANCE_TESTNET", "false").lower() == "true"

    # PayPal
    PAYPAL_CLIENT_ID = os.getenv("PAYPAL_CLIENT_ID", "")
    PAYPAL_CLIENT_SECRET = os.getenv("PAYPAL_CLIENT_SECRET", "")
    PAYPAL_MODE = os.getenv("PAYPAL_MODE", "sandbox")

    # Stripe
    STRIPE_PUBLISHABLE_KEY = os.getenv("STRIPE_PUBLISHABLE_KEY", "")
    STRIPE_SECRET_KEY = os.getenv("STRIPE_SECRET_KEY", "")
    STRIPE_WEBHOOK_SECRET = os.getenv("STRIPE_WEBHOOK_SECRET", "")

    # Trading
    DEFAULT_TRADING_PAIR = os.getenv("DEFAULT_TRADING_PAIR", "BTCUSDT")
    TRADE_PERCENTAGE = float(os.getenv("TRADE_PERCENTAGE", "5"))
    STOP_LOSS_PERCENT = float(os.getenv("STOP_LOSS_PERCENT", "2"))
    TAKE_PROFIT_PERCENT = float(os.getenv("TAKE_PROFIT_PERCENT", "4"))
    MIN_BALANCE_USDT = float(os.getenv("MIN_BALANCE_USDT", "10"))

    # Admin
    ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@bot-tradeo.com")
    ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin123")
