import logging
from flask import Blueprint, redirect, url_for, flash, request, jsonify
from flask_login import login_required, current_user
from database.models import db, Trade, BotConfig, User
from bot.binance_client import get_client, get_symbol_price, get_account_balance
from bot.trading_bot import run_bot_cycle, sync_local_balance_from_binance
from bot.risk_manager import RiskManager
from datetime import datetime

logger = logging.getLogger(__name__)
bot_bp = Blueprint("bot", __name__)

MIN_USDT_TO_TRADE = 10.0


@bot_bp.route("/bot/toggle", methods=["POST"])
@login_required
def toggle_bot():
    bot_cfg = BotConfig.query.filter_by(user_id=current_user.id).first()
    if not bot_cfg or not bot_cfg.binance_api_key:
        flash("Configura tus API Keys de Binance antes de activar el bot.", "warning")
        return redirect(url_for("dashboard.settings"))

    # Al activar: verificar que AMBOS balances (local y Binance) son suficientes
    if not current_user.bot_active:
        # 1. Verificar saldo local (depositado en la plataforma)
        if current_user.balance_usdt < MIN_USDT_TO_TRADE:
            flash(
                f"Necesitas depositar al menos ${MIN_USDT_TO_TRADE:.0f} USDT en la plataforma "
                f"antes de activar el bot. Saldo actual: ${current_user.balance_usdt:.2f} USDT.",
                "warning",
            )
            return redirect(url_for("payments.deposit"))

        # 2. Verificar saldo real en Binance
        try:
            client = get_client(bot_cfg.binance_api_key, bot_cfg.binance_api_secret)
            binance_balance = get_account_balance(client, "USDT")
            if binance_balance < MIN_USDT_TO_TRADE:
                flash(
                    f"Tu cuenta Binance tiene solo ${binance_balance:.2f} USDT disponibles. "
                    f"Necesitas al menos ${MIN_USDT_TO_TRADE:.0f} USDT en Binance para operar. "
                    f"Deposita USDT directamente en tu cuenta Binance.",
                    "warning",
                )
                return redirect(url_for("dashboard.home"))
        except Exception as e:
            logger.error("Error verificando balance Binance para usuario %s: %s", current_user.id, e)
            flash(
                "No se pudo verificar el saldo en Binance. "
                "Comprueba que tus API Keys son correctas y tienen permisos de lectura.",
                "danger",
            )
            return redirect(url_for("dashboard.settings"))

    current_user.bot_active = not current_user.bot_active
    db.session.commit()
    status = "activado" if current_user.bot_active else "desactivado"
    flash(f"Bot de trading {status}.", "success" if current_user.bot_active else "info")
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
            real_exit = (
                float(order["fills"][0]["price"]) if order.get("fills")
                else get_symbol_price(client, trade.symbol)
            )
            rm = RiskManager(0, 0, 0, 0)
            profit_usdt, profit_pct = rm.calculate_profit(trade, real_exit)

            trade.exit_price     = real_exit
            trade.profit_usdt    = profit_usdt
            trade.profit_percent = profit_pct
            trade.status         = "closed"
            trade.close_reason   = "manual"
            trade.closed_at      = datetime.utcnow()

            # Reflejar el resultado en el balance local
            exit_value = real_exit * trade.quantity
            current_user.balance_usdt += exit_value

            db.session.commit()
            flash(
                f"Trade cerrado. Valor recuperado: ${exit_value:.4f} USDT | "
                f"P&L: ${profit_usdt:+.4f} ({profit_pct:+.2f}%)",
                "info",
            )
        else:
            flash("Error cerrando el trade en Binance.", "danger")
    except Exception as e:
        logger.error("Error cerrando trade %s: %s", trade_id, e)
        flash("Error técnico al cerrar el trade.", "danger")

    return redirect(url_for("dashboard.trades"))


@bot_bp.route("/bot/sync-balance", methods=["POST"])
@login_required
def sync_balance():
    """Sincroniza el balance local con el saldo real de Binance."""
    from flask import current_app
    ok, result = sync_local_balance_from_binance(
        current_user.id,
        current_app._get_current_object(),
    )
    if ok:
        flash(f"Balance sincronizado desde Binance: ${result:.4f} USDT", "success")
    else:
        flash(f"No se pudo sincronizar: {result}", "warning")
    return redirect(url_for("dashboard.home"))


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
