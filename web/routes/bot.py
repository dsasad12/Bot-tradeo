import logging
from flask import Blueprint, redirect, url_for, flash, request, jsonify
from flask_login import login_required, current_user
from database.models import db, Trade, BotConfig, User
from bot.binance_client import get_client, get_symbol_price
from bot.trading_bot import run_bot_cycle
from datetime import datetime

logger = logging.getLogger(__name__)
bot_bp = Blueprint("bot", __name__)


@bot_bp.route("/bot/toggle", methods=["POST"])
@login_required
def toggle_bot():
    bot_cfg = BotConfig.query.filter_by(user_id=current_user.id).first()
    if not bot_cfg or not bot_cfg.binance_api_key:
        flash("Configura tus API Keys de Binance antes de activar el bot.", "warning")
        return redirect(url_for("dashboard.settings"))

    if current_user.balance_usdt < 10:
        flash("Necesitas al menos $10 USDT en tu saldo para activar el bot.", "warning")
        return redirect(url_for("dashboard.home"))

    current_user.bot_active = not current_user.bot_active
    db.session.commit()
    status = "activado" if current_user.bot_active else "desactivado"
    flash(f"Bot de trading {status}.", "success")
    return redirect(url_for("dashboard.home"))


@bot_bp.route("/bot/close-trade/<int:trade_id>", methods=["POST"])
@login_required
def close_trade(trade_id):
    trade = Trade.query.filter_by(id=trade_id, user_id=current_user.id, status="open").first_or_404()
    bot_cfg = BotConfig.query.filter_by(user_id=current_user.id).first()

    try:
        client = get_client(bot_cfg.binance_api_key, bot_cfg.binance_api_secret)
        from bot.binance_client import place_market_sell
        order = place_market_sell(client, trade.symbol, trade.quantity)
        if order:
            exit_price = float(order.get("fills", [{}])[0].get("price", 0)) if order.get("fills") else get_symbol_price(client, trade.symbol)
            from bot.risk_manager import RiskManager
            rm = RiskManager(0, 0, 0, 0)
            profit_usdt, profit_pct = rm.calculate_profit(trade, exit_price)
            trade.exit_price = exit_price
            trade.profit_usdt = profit_usdt
            trade.profit_percent = profit_pct
            trade.status = "closed"
            trade.close_reason = "manual"
            trade.closed_at = datetime.utcnow()
            db.session.commit()
            flash(f"Trade cerrado manualmente. P&L: ${profit_usdt:.4f} ({profit_pct:.2f}%)", "info")
        else:
            flash("Error cerrando el trade en Binance.", "danger")
    except Exception as e:
        logger.error("Error cerrando trade %s: %s", trade_id, e)
        flash("Error técnico al cerrar el trade.", "danger")

    return redirect(url_for("dashboard.trades"))


@bot_bp.route("/bot/run-cycle", methods=["POST"])
@login_required
def run_cycle():
    """Fuerza un ciclo manual del bot."""
    from flask import current_app
    try:
        run_bot_cycle(current_user.id, current_app._get_current_object())
        flash("Ciclo del bot ejecutado.", "info")
    except Exception as e:
        logger.error("Error en ciclo manual: %s", e)
        flash("Error ejecutando ciclo del bot.", "danger")
    return redirect(url_for("dashboard.home"))
