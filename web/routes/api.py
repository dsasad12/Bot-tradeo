"""API JSON para el dashboard en tiempo real. Usa la cuenta Binance del operador."""
import logging
from flask import Blueprint, jsonify, request
from flask_login import login_required, current_user
from database.models import Trade, BotConfig
from bot.binance_client import get_symbol_price, get_klines
from bot.strategies import get_indicators, get_signal
from bot.trading_bot import get_operator_client
from binance.client import Client

logger = logging.getLogger(__name__)
api_bp = Blueprint("api", __name__)


def _client():
    """Cliente Binance del operador."""
    return get_operator_client()


@api_bp.route("/price/<symbol>")
@login_required
def live_price(symbol):
    try:
        price = get_symbol_price(_client(), symbol.upper())
        return jsonify({"symbol": symbol.upper(), "price": price})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@api_bp.route("/indicators/<symbol>")
@login_required
def live_indicators(symbol):
    try:
        bot_cfg = BotConfig.query.filter_by(user_id=current_user.id).first()
        klines  = get_klines(_client(), symbol.upper(), Client.KLINE_INTERVAL_15MINUTE, 200)
        ind     = get_indicators(klines)
        cfg     = {
            "rsi_period":    bot_cfg.rsi_period    if bot_cfg else 14,
            "rsi_oversold":  bot_cfg.rsi_oversold  if bot_cfg else 30,
            "rsi_overbought": bot_cfg.rsi_overbought if bot_cfg else 70,
        }
        signal = get_signal(
            bot_cfg.active_strategy if bot_cfg else "RSI_MACD",
            klines, cfg,
        )
        ind["signal"]   = signal
        ind["strategy"] = bot_cfg.active_strategy if bot_cfg else "RSI_MACD"
        return jsonify(ind)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@api_bp.route("/stats")
@login_required
def user_stats():
    closed  = Trade.query.filter_by(user_id=current_user.id, status="closed").all()
    opened  = Trade.query.filter_by(user_id=current_user.id, status="open").all()
    profit  = sum(t.profit_usdt for t in closed if t.profit_usdt)
    winning = [t for t in closed if t.profit_usdt and t.profit_usdt > 0]
    win_rate = round(len(winning) / len(closed) * 100, 1) if closed else 0
    return jsonify({
        "balance_usdt":      current_user.balance_usdt,
        "total_profit_usdt": round(profit, 4),
        "total_trades":      len(closed),
        "open_trades":       len(opened),
        "win_rate":          win_rate,
        "bot_active":        current_user.bot_active,
    })


@api_bp.route("/open-trades")
@login_required
def open_trades():
    trades = Trade.query.filter_by(user_id=current_user.id, status="open").all()
    result = []
    for t in trades:
        current_price = None
        pnl = None
        try:
            current_price = get_symbol_price(_client(), t.symbol)
            if current_price:
                pnl = round((current_price - t.entry_price) * t.quantity, 4)
        except Exception:
            pass
        result.append({
            "id":             t.id,
            "symbol":         t.symbol,
            "side":           t.side,
            "quantity":       t.quantity,
            "entry_price":    t.entry_price,
            "stop_loss":      t.stop_loss_price,
            "take_profit":    t.take_profit_price,
            "current_price":  current_price,
            "unrealized_pnl": pnl,
            "strategy":       t.strategy,
            "opened_at":      t.opened_at.isoformat(),
        })
    return jsonify(result)


@api_bp.route("/klines/<symbol>")
@login_required
def klines(symbol):
    interval_map = {
        "1m":  Client.KLINE_INTERVAL_1MINUTE,
        "5m":  Client.KLINE_INTERVAL_5MINUTE,
        "15m": Client.KLINE_INTERVAL_15MINUTE,
        "1h":  Client.KLINE_INTERVAL_1HOUR,
        "4h":  Client.KLINE_INTERVAL_4HOUR,
        "1d":  Client.KLINE_INTERVAL_1DAY,
    }
    interval = request.args.get("interval", "15m")
    try:
        data = get_klines(_client(), symbol.upper(), interval_map.get(interval, Client.KLINE_INTERVAL_15MINUTE), 100)
        return jsonify(data)
    except Exception as e:
        return jsonify({"error": str(e)}), 500
