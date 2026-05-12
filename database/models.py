from datetime import datetime
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()


class User(UserMixin, db.Model):
    __tablename__ = "users"
    id            = db.Column(db.Integer, primary_key=True)
    email         = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    is_admin      = db.Column(db.Boolean, default=False)

    # Saldo asignado al usuario dentro del fondo del operador (en USDT).
    # Se incrementa con cada depósito aprobado (PayPal/Stripe/Cripto).
    # El bot tradea desde la cuenta Binance del OPERADOR usando este saldo
    # como límite máximo de exposición por usuario.
    balance_usdt  = db.Column(db.Float, default=0.0)

    created_at    = db.Column(db.DateTime, default=datetime.utcnow)
    bot_active    = db.Column(db.Boolean, default=False)
    trading_pair  = db.Column(db.String(20), default="BTCUSDT")
    trade_percentage = db.Column(db.Float, default=5.0)
    stop_loss     = db.Column(db.Float, default=2.0)
    take_profit   = db.Column(db.Float, default=4.0)

    deposits = db.relationship("Deposit", backref="user", lazy=True)
    trades   = db.relationship("Trade",   backref="user", lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @property
    def total_profit(self):
        return sum(
            t.profit_usdt for t in self.trades
            if t.status == "closed" and t.profit_usdt
        )

    @property
    def total_trades(self):
        return len([t for t in self.trades if t.status == "closed"])

    @property
    def winning_trades(self):
        return len([
            t for t in self.trades
            if t.status == "closed" and t.profit_usdt and t.profit_usdt > 0
        ])

    @property
    def win_rate(self):
        total = self.total_trades
        return round((self.winning_trades / total) * 100, 1) if total else 0


class Deposit(db.Model):
    __tablename__ = "deposits"
    id           = db.Column(db.Integer, primary_key=True)
    user_id      = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    amount_usdt  = db.Column(db.Float, nullable=False)
    method       = db.Column(db.String(30), nullable=False)   # paypal / stripe / crypto_btc / ...
    status       = db.Column(db.String(20), default="pending") # pending / completed / failed
    external_id  = db.Column(db.String(200))   # ID de PayPal/Stripe
    tx_hash      = db.Column(db.String(200))   # hash de tx cripto
    wallet_address = db.Column(db.String(200))
    created_at   = db.Column(db.DateTime, default=datetime.utcnow)
    completed_at = db.Column(db.DateTime)
    notes        = db.Column(db.String(500))


class Trade(db.Model):
    __tablename__ = "trades"
    id              = db.Column(db.Integer, primary_key=True)
    user_id         = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    symbol          = db.Column(db.String(20), nullable=False)
    side            = db.Column(db.String(10), nullable=False)      # BUY / SELL
    quantity        = db.Column(db.Float, nullable=False)
    entry_price     = db.Column(db.Float, nullable=False)
    exit_price      = db.Column(db.Float)
    stop_loss_price  = db.Column(db.Float)
    take_profit_price = db.Column(db.Float)
    status          = db.Column(db.String(20), default="open")      # open / closed / cancelled
    strategy        = db.Column(db.String(50))
    binance_order_id = db.Column(db.String(100))
    profit_usdt     = db.Column(db.Float)
    profit_percent  = db.Column(db.Float)
    opened_at       = db.Column(db.DateTime, default=datetime.utcnow)
    closed_at       = db.Column(db.DateTime)
    close_reason    = db.Column(db.String(50))  # take_profit / stop_loss / manual / signal


class BotConfig(db.Model):
    """
    Configuración de estrategia por usuario.
    Las API Keys de Binance ya NO se guardan aquí — el bot usa la cuenta
    del OPERADOR configurada en las variables de entorno (.env).
    """
    __tablename__    = "bot_config"
    id               = db.Column(db.Integer, primary_key=True)
    user_id          = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    active_strategy  = db.Column(db.String(50), default="RSI_MACD")
    rsi_period       = db.Column(db.Integer, default=14)
    rsi_oversold     = db.Column(db.Float, default=30.0)
    rsi_overbought   = db.Column(db.Float, default=70.0)
    macd_fast        = db.Column(db.Integer, default=12)
    macd_slow        = db.Column(db.Integer, default=26)
    macd_signal      = db.Column(db.Integer, default=9)
    bb_period        = db.Column(db.Integer, default=20)
    bb_std           = db.Column(db.Float, default=2.0)
    updated_at       = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class PriceAlert(db.Model):
    __tablename__ = "price_alerts"
    id            = db.Column(db.Integer, primary_key=True)
    user_id       = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    symbol        = db.Column(db.String(20), nullable=False)
    target_price  = db.Column(db.Float, nullable=False)
    condition     = db.Column(db.String(10), nullable=False)  # above / below
    triggered     = db.Column(db.Boolean, default=False)
    created_at    = db.Column(db.DateTime, default=datetime.utcnow)
