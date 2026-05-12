"""
Motor de trading — Modelo de fondo gestionado por el operador.

Arquitectura:
  - El OPERADOR tiene UNA cuenta Binance configurada en .env
  - Los USUARIOS depositan vía PayPal/Stripe/Cripto → dinero llega al operador
  - Cada usuario tiene un balance_usdt en BD que representa su parte del fondo
  - El bot asigna operaciones proporcionales al balance de cada usuario
  - Las ganancias y pérdidas se reflejan automáticamente en el balance del usuario

Flujo de un ciclo:
  1. Para cada usuario con bot_active=True:
     a. Calcula su presupuesto efectivo (balance_usdt del usuario)
     b. Verifica que el fondo del operador en Binance tiene liquidez suficiente
     c. Si hay señal de compra, abre una posición proporcional en Binance
     d. Descuenta el coste del balance del usuario
  2. Gestiona posiciones abiertas (SL/TP) y actualiza balances al cerrar
"""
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
from config import Config
from binance.client import Client

logger = logging.getLogger(__name__)

KLINE_INTERVAL = Client.KLINE_INTERVAL_15MINUTE

# Cliente Binance único del operador (inicializado la primera vez que se usa)
_operator_client = None


def get_operator_client():
    """Retorna el cliente Binance del operador, reutilizando la instancia."""
    global _operator_client
    if _operator_client is None:
        if not Config.BINANCE_API_KEY or not Config.BINANCE_API_SECRET:
            raise RuntimeError(
                "Las API Keys de Binance del operador no están configuradas en .env. "
                "Añade BINANCE_API_KEY y BINANCE_API_SECRET."
            )
        _operator_client = get_client(Config.BINANCE_API_KEY, Config.BINANCE_API_SECRET)
    return _operator_client


def get_operator_balance():
    """Balance USDT real disponible en la cuenta Binance del operador."""
    return get_account_balance(get_operator_client(), "USDT")


def run_bot_cycle(user_id, app):
    """
    Ejecuta un ciclo completo del bot para un usuario.
    Opera desde la cuenta Binance del operador usando el balance
    asignado al usuario como límite de exposición.
    """
    with app.app_context():
        user = User.query.get(user_id)
        if not user or not user.bot_active:
            return

        bot_cfg = BotConfig.query.filter_by(user_id=user_id).first()
        if not bot_cfg:
            return

        try:
            client = get_operator_client()
        except RuntimeError as e:
            logger.error("Binance del operador no configurado: %s", e)
            return

        cfg_dict = {
            "rsi_period":    bot_cfg.rsi_period,
            "rsi_oversold":  bot_cfg.rsi_oversold,
            "rsi_overbought": bot_cfg.rsi_overbought,
            "macd_fast":     bot_cfg.macd_fast,
            "macd_slow":     bot_cfg.macd_slow,
            "macd_signal":   bot_cfg.macd_signal,
            "bb_period":     bot_cfg.bb_period,
            "bb_std":        bot_cfg.bb_std,
        }

        symbol = user.trading_pair
        rm = RiskManager(
            stop_loss_pct=user.stop_loss,
            take_profit_pct=user.take_profit,
            trade_pct=user.trade_percentage,
            min_balance=10.0,
        )

        # 1. Gestionar posiciones abiertas de este usuario (SL/TP)
        open_trades = Trade.query.filter_by(user_id=user_id, status="open").all()
        for trade in open_trades:
            current_price = get_symbol_price(client, trade.symbol)
            if current_price is None:
                continue
            close_reason = rm.should_close_trade(trade, current_price)
            if close_reason:
                _close_trade(client, trade, current_price, close_reason, app)

        # 2. No abrir nueva posición si ya hay una abierta en el mismo par
        if Trade.query.filter_by(user_id=user_id, symbol=symbol, status="open").first():
            logger.info("Usuario %s ya tiene posición abierta en %s", user_id, symbol)
            return

        # 3. Obtener señal técnica
        klines = get_klines(client, symbol, KLINE_INTERVAL, limit=200)
        if not klines:
            return

        signal = get_signal(bot_cfg.active_strategy, klines, cfg_dict)
        if signal != "BUY":
            return

        # 4. Calcular presupuesto
        #
        #    user.balance_usdt  = fondos que el usuario depositó (PayPal/Stripe/Cripto).
        #                         Es el dinero real que llegó a la cuenta del operador.
        #    operator_balance   = USDT disponible en la cuenta Binance del operador.
        #
        #    Se usa el mínimo de los dos para asegurar que:
        #      a) No se excede el límite del usuario (su depósito).
        #      b) No se intenta operar si el fondo del operador no tiene liquidez.
        #
        user_budget      = user.balance_usdt
        operator_balance = get_operator_balance()
        effective        = min(user_budget, operator_balance)

        logger.info(
            "Usuario %s | Budget usuario: $%.2f | Fondo operador: $%.2f | Efectivo: $%.2f",
            user_id, user_budget, operator_balance, effective,
        )

        trade_usdt = rm.get_trade_amount(effective)
        if trade_usdt <= 0:
            logger.warning(
                "Sin liquidez para usuario %s. "
                "Budget usuario: $%.2f | Fondo operador: $%.2f",
                user_id, user_budget, operator_balance,
            )
            return

        current_price = get_symbol_price(client, symbol)
        if current_price is None:
            return

        qty = calculate_quantity(client, symbol, trade_usdt, current_price)
        if not qty or qty <= 0:
            logger.warning("Cantidad inválida para %s (trade_usdt=%.4f)", symbol, trade_usdt)
            return

        # 5. Ejecutar compra en la cuenta Binance del operador
        order = place_market_buy(client, symbol, qty)
        if not order:
            return

        filled_price = (
            float(order["fills"][0]["price"]) if order.get("fills") else current_price
        )
        filled_qty = float(order.get("executedQty", qty))
        cost_usdt  = filled_price * filled_qty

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

        # Reservar el coste en el balance del usuario
        user.balance_usdt -= cost_usdt
        db.session.commit()

        logger.info(
            "Trade abierto para usuario %s: %s BUY %.6f @ %.4f | Coste: $%.4f | SL: %.4f | TP: %.4f",
            user_id, symbol, filled_qty, filled_price, cost_usdt,
            trade.stop_loss_price, trade.take_profit_price,
        )


def _close_trade(client, trade, exit_price, reason, app):
    """
    Cierra una posición en Binance y actualiza el balance del usuario.
    El valor de salida (capital ± P&L) se devuelve al balance del usuario.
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

        trade.exit_price     = real_exit
        trade.profit_usdt    = profit_usdt
        trade.profit_percent = profit_pct
        trade.status         = "closed"
        trade.close_reason   = reason
        trade.closed_at      = datetime.utcnow()

        # Devolver al balance del usuario el valor de salida real
        exit_value = real_exit * trade.quantity
        user = User.query.get(trade.user_id)
        if user:
            user.balance_usdt += exit_value

        db.session.commit()
        logger.info(
            "Trade cerrado | Usuario %s | %s | Razón: %s | P&L: %+.4f USDT (%+.2f%%)",
            trade.user_id, trade.symbol, reason, profit_usdt, profit_pct,
        )


def sync_local_balance_from_binance(user_id, app):
    """
    Permite al admin sincronizar el balance de un usuario con el fondo real del operador.
    Solo disponible sin trades abiertos para evitar inconsistencias.
    No se usa en producción normal — el balance se actualiza automáticamente
    al abrir/cerrar cada trade.
    """
    with app.app_context():
        user = User.query.get(user_id)
        if not user:
            return False, "Usuario no encontrado"

        open_trades = Trade.query.filter_by(user_id=user_id, status="open").count()
        if open_trades:
            return False, f"Hay {open_trades} trade(s) abierto(s). Ciérralos antes de sincronizar."

        try:
            operator_balance = get_operator_balance()
        except Exception as e:
            return False, f"Error conectando a Binance: {e}"

        old = user.balance_usdt
        # Limitar al balance del operador (no puede asignarse más de lo disponible)
        user.balance_usdt = min(user.balance_usdt, operator_balance)
        db.session.commit()

        return True, user.balance_usdt


def get_market_overview(symbols=None):
    """Resumen de mercado usando la cuenta del operador."""
    if symbols is None:
        symbols = ["BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT", "XRPUSDT"]
    try:
        client = get_operator_client()
    except RuntimeError:
        return []
    overview = []
    for sym in symbols:
        price = get_symbol_price(client, sym)
        if price:
            klines = get_klines(client, sym, KLINE_INTERVAL, limit=200)
            indicators = get_indicators(klines) if klines else {}
            overview.append({"symbol": sym, "price": price, **indicators})
    return overview
