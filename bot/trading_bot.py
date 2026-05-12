import logging
from datetime import datetime

from bot.binance_client import (
    get_client,
    get_account_balance,
    get_symbol_price,
    get_klines,
    place_market_buy,
    place_market_sell,
    calculate_quantity,
)
from bot.strategies import get_signal, get_indicators
from bot.risk_manager import RiskManager
from database.models import db, Trade, User, BotConfig
from binance.client import Client

logger = logging.getLogger(__name__)

KLINE_INTERVAL = Client.KLINE_INTERVAL_15MINUTE


def run_bot_cycle(user_id, app):
    """Ejecuta un ciclo completo del bot para el usuario dado."""
    with app.app_context():
        user = User.query.get(user_id)
        if not user or not user.bot_active:
            return

        bot_cfg = BotConfig.query.filter_by(user_id=user_id).first()
        if not bot_cfg or not bot_cfg.binance_api_key:
            logger.warning("Usuario %s no tiene API Key de Binance configurada", user_id)
            return

        cfg_dict = {
            "rsi_period": bot_cfg.rsi_period,
            "rsi_oversold": bot_cfg.rsi_oversold,
            "rsi_overbought": bot_cfg.rsi_overbought,
            "macd_fast": bot_cfg.macd_fast,
            "macd_slow": bot_cfg.macd_slow,
            "macd_signal": bot_cfg.macd_signal,
            "bb_period": bot_cfg.bb_period,
            "bb_std": bot_cfg.bb_std,
        }

        client = get_client(bot_cfg.binance_api_key, bot_cfg.binance_api_secret)
        symbol = user.trading_pair
        rm = RiskManager(
            stop_loss_pct=user.stop_loss,
            take_profit_pct=user.take_profit,
            trade_pct=user.trade_percentage,
            min_balance=10.0,
        )

        # 1. Gestionar posiciones abiertas (verificar SL/TP)
        open_trades = Trade.query.filter_by(user_id=user_id, status="open").all()
        for trade in open_trades:
            current_price = get_symbol_price(client, trade.symbol)
            if current_price is None:
                continue
            close_reason = rm.should_close_trade(trade, current_price)
            if close_reason:
                _close_trade(client, trade, current_price, close_reason, app)

        # 2. No abrir nueva posición si ya hay una abierta en ese par
        open_on_pair = Trade.query.filter_by(user_id=user_id, symbol=symbol, status="open").first()
        if open_on_pair:
            logger.info("Posición abierta en %s para usuario %s — esperando cierre", symbol, user_id)
            return

        # 3. Analizar mercado y obtener señal
        klines = get_klines(client, symbol, KLINE_INTERVAL, limit=200)
        if not klines:
            return

        signal = get_signal(bot_cfg.active_strategy, klines, cfg_dict)
        if signal != "BUY":
            return

        # 4. Calcular presupuesto efectivo de trading
        #
        #    balance_binance = USDT real disponible en la cuenta Binance del usuario
        #    balance_local   = saldo acreditado en esta plataforma (depósitos PayPal/Stripe/Cripto)
        #
        #    El bot opera con el MÍNIMO de ambos valores para garantizar que:
        #      a) No se gaste más de lo que el usuario depositó en la plataforma.
        #      b) No se intente operar con fondos que no existen en Binance.
        #
        balance_binance = get_account_balance(client, "USDT")
        balance_local   = user.balance_usdt
        effective_balance = min(balance_binance, balance_local)

        logger.info(
            "Balance usuario %s — Binance: %.2f USDT | Local: %.2f USDT | Efectivo: %.2f USDT",
            user_id, balance_binance, balance_local, effective_balance,
        )

        trade_usdt = rm.get_trade_amount(effective_balance)
        if trade_usdt <= 0:
            logger.warning(
                "Presupuesto insuficiente para usuario %s (efectivo=%.2f). "
                "Deposita en la plataforma y asegúrate de tener USDT en Binance.",
                user_id, effective_balance,
            )
            return

        current_price = get_symbol_price(client, symbol)
        if current_price is None:
            return

        qty = calculate_quantity(client, symbol, trade_usdt, current_price)
        if qty is None or qty <= 0:
            logger.warning("Cantidad calculada inválida para %s (trade_usdt=%.4f)", symbol, trade_usdt)
            return

        # 5. Ejecutar la orden de compra en Binance
        order = place_market_buy(client, symbol, qty)
        if not order:
            return

        filled_price = (
            float(order["fills"][0]["price"]) if order.get("fills") else current_price
        )
        filled_qty   = float(order.get("executedQty", qty))
        cost_usdt    = filled_price * filled_qty

        trade = Trade(
            user_id=user_id,
            symbol=symbol,
            side="BUY",
            quantity=filled_qty,
            entry_price=filled_price,
            stop_loss_price=rm.get_stop_loss_price(filled_price, "BUY"),
            take_profit_price=rm.get_take_profit_price(filled_price, "BUY"),
            status="open",
            strategy=bot_cfg.active_strategy,
            binance_order_id=str(order.get("orderId", "")),
            opened_at=datetime.utcnow(),
        )
        db.session.add(trade)

        # Reservar el coste del trade en el balance local (fondos en uso)
        user.balance_usdt -= cost_usdt
        db.session.commit()

        logger.info(
            "Trade abierto: %s BUY qty=%.6f @ %.4f | Coste: %.4f USDT | SL: %.4f | TP: %.4f",
            symbol, filled_qty, filled_price, cost_usdt,
            trade.stop_loss_price, trade.take_profit_price,
        )


def _close_trade(client, trade, exit_price, reason, app):
    """
    Cierra un trade en Binance, calcula el P&L y lo refleja en el balance local.
    El balance local queda actualizado con el resultado real de la operación.
    """
    with app.app_context():
        order = place_market_sell(client, trade.symbol, trade.quantity)
        if not order:
            return

        real_exit = (
            float(order["fills"][0]["price"]) if order.get("fills") else exit_price
        )

        rm = RiskManager(0, 0, 0, 0)
        profit_usdt, profit_pct = rm.calculate_profit(trade, real_exit)

        trade.exit_price    = real_exit
        trade.profit_usdt   = profit_usdt
        trade.profit_percent = profit_pct
        trade.status        = "closed"
        trade.close_reason  = reason
        trade.closed_at     = datetime.utcnow()

        # Devolver al balance local el valor de salida real (capital + P&L)
        # capital_original = entry_price * quantity
        # valor_salida     = real_exit   * quantity
        # diferencia       = profit_usdt (puede ser negativo si hubo pérdida)
        exit_value = real_exit * trade.quantity
        user = User.query.get(trade.user_id)
        if user:
            user.balance_usdt += exit_value
            logger.info(
                "Balance local usuario %s actualizado: +%.4f USDT (P&L: %+.4f USDT, %.2f%%)",
                trade.user_id, exit_value, profit_usdt, profit_pct,
            )

        db.session.commit()

        logger.info(
            "Trade cerrado: %s | Razón: %s | P&L: %+.4f USDT (%+.2f%%)",
            trade.symbol, reason, profit_usdt, profit_pct,
        )


def sync_local_balance_from_binance(user_id, app):
    """
    Sincroniza el balance local de la BD con el saldo real de Binance.
    Útil para corregir desfases tras un error o una recarga manual de Binance.
    Solo actualiza si no hay trades abiertos (evita interferir con posiciones activas).
    """
    with app.app_context():
        user = User.query.get(user_id)
        bot_cfg = BotConfig.query.filter_by(user_id=user_id).first()
        if not user or not bot_cfg or not bot_cfg.binance_api_key:
            return False, "API keys no configuradas"

        open_trades = Trade.query.filter_by(user_id=user_id, status="open").count()
        if open_trades > 0:
            return False, f"Hay {open_trades} trade(s) abierto(s). Ciérralos antes de sincronizar."

        client = get_client(bot_cfg.binance_api_key, bot_cfg.binance_api_secret)
        binance_balance = get_account_balance(client, "USDT")

        old_balance = user.balance_usdt
        user.balance_usdt = binance_balance
        db.session.commit()

        logger.info(
            "Balance usuario %s sincronizado desde Binance: %.4f → %.4f USDT",
            user_id, old_balance, binance_balance,
        )
        return True, binance_balance


def get_market_overview(client, symbols=None):
    """Retorna resumen de mercado para varios pares."""
    if symbols is None:
        symbols = ["BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT", "XRPUSDT"]
    overview = []
    for sym in symbols:
        price = get_symbol_price(client, sym)
        if price:
            klines = get_klines(client, sym, KLINE_INTERVAL, limit=200)
            indicators = get_indicators(klines) if klines else {}
            overview.append({"symbol": sym, "price": price, **indicators})
    return overview
