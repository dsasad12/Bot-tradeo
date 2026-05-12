import logging
from flask import Blueprint, render_template, request, flash, redirect, url_for
from flask_login import login_required, current_user
from database.models import db, Trade, Deposit, BotConfig
from bot.binance_client import get_klines
from bot.strategies import get_indicators
from bot.trading_bot import get_market_overview, get_operator_client
from binance.client import Client

logger = logging.getLogger(__name__)
dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.route("/dashboard")
@login_required
def home():
    recent_trades = (
        Trade.query.filter_by(user_id=current_user.id)
        .order_by(Trade.opened_at.desc())
        .limit(10)
        .all()
    )
    recent_deposits = (
        Deposit.query.filter_by(user_id=current_user.id)
        .order_by(Deposit.created_at.desc())
        .limit(5)
        .all()
    )

    bot_cfg    = BotConfig.query.filter_by(user_id=current_user.id).first()
    indicators = {}
    market_data = []

    # Los indicadores usan la cuenta del operador (no necesita API keys del usuario)
    try:
        client     = get_operator_client()
        klines     = get_klines(client, current_user.trading_pair, Client.KLINE_INTERVAL_15MINUTE, 200)
        indicators = get_indicators(klines)
        market_data = get_market_overview()
    except Exception as e:
        logger.warning("No se pudieron cargar indicadores de mercado: %s", e)

    return render_template(
        "dashboard/home.html",
        recent_trades=recent_trades,
        recent_deposits=recent_deposits,
        bot_cfg=bot_cfg,
        indicators=indicators,
        market_data=market_data,
    )


@dashboard_bp.route("/trades")
@login_required
def trades():
    page   = request.args.get("page", 1, type=int)
    status = request.args.get("status", "all")
    q = Trade.query.filter_by(user_id=current_user.id)
    if status != "all":
        q = q.filter_by(status=status)
    trades_pag = q.order_by(Trade.opened_at.desc()).paginate(page=page, per_page=20)
    return render_template("dashboard/trades.html", trades=trades_pag, status=status)


@dashboard_bp.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    bot_cfg = BotConfig.query.filter_by(user_id=current_user.id).first()
    if not bot_cfg:
        bot_cfg = BotConfig(user_id=current_user.id)
        db.session.add(bot_cfg)
        db.session.commit()

    if request.method == "POST":
        current_user.trading_pair    = request.form.get("trading_pair", "BTCUSDT")
        current_user.trade_percentage = float(request.form.get("trade_percentage", 5))
        current_user.stop_loss       = float(request.form.get("stop_loss", 2))
        current_user.take_profit     = float(request.form.get("take_profit", 4))

        bot_cfg.active_strategy  = request.form.get("strategy", "RSI_MACD")
        bot_cfg.rsi_period       = int(request.form.get("rsi_period", 14))
        bot_cfg.rsi_oversold     = float(request.form.get("rsi_oversold", 30))
        bot_cfg.rsi_overbought   = float(request.form.get("rsi_overbought", 70))
        bot_cfg.macd_fast        = int(request.form.get("macd_fast", 12))
        bot_cfg.macd_slow        = int(request.form.get("macd_slow", 26))
        bot_cfg.macd_signal      = int(request.form.get("macd_signal", 9))
        bot_cfg.bb_period        = int(request.form.get("bb_period", 20))
        bot_cfg.bb_std           = float(request.form.get("bb_std", 2.0))
        db.session.commit()
        flash("Configuración actualizada.", "success")

    return render_template("dashboard/settings.html", bot_cfg=bot_cfg)
