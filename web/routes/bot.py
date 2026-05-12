import logging
from flask import Blueprint, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from database.models import db, Trade, BotConfig
from bot.binance_client import get_symbol_price
from bot.trading_bot import run_bot_cycle, sync_local_balance_from_binance, get_operator_client, get_operator_balance
from bot.risk_manager import RiskManager
from datetime import datetime

logger = logging.getLogger(__name__)
bot_bp = Blueprint("bot", __name__)

MIN_USDT = 10.0


@bot_bp.route("/bot/toggle", methods=["POST"])
@login_required
def toggle_bot():
    """Activa o desactiva el bot para el usuario actual."""
    if not current_user.bot_active:
        # Verificar que el usuario tiene saldo depositado en la plataforma
        if current_user.balance_usdt < MIN_USDT:
            flash(
                f"Necesitas al menos ${MIN_USDT:.0f} USDT de saldo para activar el bot. "
                f"Tu saldo actual es ${current_user.balance_usdt:.2f} USDT.",
                "warning",
            )
            return redirect(url_for("payments.deposit"))

        # Verificar que la cuenta Binance del operador tiene liquidez
        try:
            op_balance = get_operator_balance()
            if op_balance < MIN_USDT:
                flash(
                    "El fondo del operador no tiene suficiente liquidez ahora mismo. "
                    "Contacta con soporte.",
                    "warning",
                )
                return redirect(url_for("dashboard.home"))
        except Exception as e:
            logger.error("Error verificando Binance del operador: %s", e)
            flash(
                "No se pudo conectar a Binance. El operador debe revisar las API Keys en .env.",
                "danger",
            )
            return redirect(url_for("dashboard.home"))

    current_user.bot_active = not current_user.bot_active
    db.session.commit()
    status = "activado" if current_user.bot_active else "desactivado"
    flash(f"Bot de trading {status}.", "success" if current_user.bot_active else "info")
    return redirect(url_for("dashboard.home"))


@bot_bp.route("/bot/close-trade/<int:trade_id>", methods=["POST"])
@login_required
def close_trade(trade_id):
    """Cierra una posición abierta de forma manual."""
    trade = Trade.query.filter_by(
        id=trade_id, user_id=current_user.id, status="open"
    ).first_or_404()

    try:
        from bot.binance_client import place_market_sell
        client = get_operator_client()
        order  = place_market_sell(client, trade.symbol, trade.quantity)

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

            # Devolver valor de salida al balance del usuario
            exit_value = real_exit * trade.quantity
            current_user.balance_usdt += exit_value
            db.session.commit()

            flash(
                f"Trade cerrado. Recuperado: ${exit_value:.4f} USDT | "
                f"P&L: ${profit_usdt:+.4f} ({profit_pct:+.2f}%)",
                "info",
            )
        else:
            flash("Error al cerrar el trade en Binance.", "danger")

    except Exception as e:
        logger.error("Error cerrando trade %s: %s", trade_id, e)
        flash("Error técnico al cerrar el trade.", "danger")

    return redirect(url_for("dashboard.trades"))


@bot_bp.route("/bot/sync-balance", methods=["POST"])
@login_required
def sync_balance():
    """Sincroniza el balance local del usuario (solo cuando no hay trades abiertos)."""
    from flask import current_app
    ok, result = sync_local_balance_from_binance(
        current_user.id,
        current_app._get_current_object(),
    )
    if ok:
        flash(f"Balance sincronizado: ${result:.4f} USDT", "success")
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
        flash(f"Error ejecutando ciclo: {e}", "danger")
    return redirect(url_for("dashboard.home"))
