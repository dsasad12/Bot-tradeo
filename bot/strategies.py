import pandas as pd
import numpy as np
import logging

logger = logging.getLogger(__name__)


def klines_to_df(klines):
    df = pd.DataFrame(klines)
    df["close"] = df["close"].astype(float)
    df["open"] = df["open"].astype(float)
    df["high"] = df["high"].astype(float)
    df["low"] = df["low"].astype(float)
    df["volume"] = df["volume"].astype(float)
    return df


def rsi(series, period=14):
    delta = series.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(com=period - 1, min_periods=period).mean()
    avg_loss = loss.ewm(com=period - 1, min_periods=period).mean()
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def macd(series, fast=12, slow=26, signal=9):
    ema_fast = series.ewm(span=fast, adjust=False).mean()
    ema_slow = series.ewm(span=slow, adjust=False).mean()
    macd_line = ema_fast - ema_slow
    signal_line = macd_line.ewm(span=signal, adjust=False).mean()
    histogram = macd_line - signal_line
    return macd_line, signal_line, histogram


def bollinger_bands(series, period=20, std_dev=2.0):
    sma = series.rolling(window=period).mean()
    std = series.rolling(window=period).std()
    upper = sma + std_dev * std
    lower = sma - std_dev * std
    return upper, sma, lower


def ema(series, period):
    return series.ewm(span=period, adjust=False).mean()


# ------------------------------------------------------------------ #
#  ESTRATEGIA 1: RSI + MACD                                           #
# ------------------------------------------------------------------ #
def strategy_rsi_macd(klines, cfg):
    """
    Compra: RSI < oversold Y cruce alcista de MACD
    Vende:  RSI > overbought Y cruce bajista de MACD
    Retorna: "BUY" | "SELL" | None
    """
    if len(klines) < 50:
        return None
    df = klines_to_df(klines)
    closes = df["close"]

    rsi_vals = rsi(closes, period=cfg.get("rsi_period", 14))
    macd_line, signal_line, hist = macd(
        closes,
        fast=cfg.get("macd_fast", 12),
        slow=cfg.get("macd_slow", 26),
        signal=cfg.get("macd_signal", 9),
    )

    current_rsi = rsi_vals.iloc[-1]
    prev_hist = hist.iloc[-2]
    curr_hist = hist.iloc[-1]

    oversold = cfg.get("rsi_oversold", 30)
    overbought = cfg.get("rsi_overbought", 70)

    # Cruce alcista: histograma pasa de negativo a positivo
    if current_rsi < oversold and prev_hist < 0 and curr_hist > 0:
        logger.info("RSI+MACD → BUY | RSI=%.2f MACD_hist=%.6f", current_rsi, curr_hist)
        return "BUY"

    # Cruce bajista
    if current_rsi > overbought and prev_hist > 0 and curr_hist < 0:
        logger.info("RSI+MACD → SELL | RSI=%.2f MACD_hist=%.6f", current_rsi, curr_hist)
        return "SELL"

    return None


# ------------------------------------------------------------------ #
#  ESTRATEGIA 2: Bollinger Bands                                       #
# ------------------------------------------------------------------ #
def strategy_bollinger(klines, cfg):
    """
    Compra cuando el precio toca la banda inferior y rebota.
    Vende cuando el precio toca la banda superior.
    """
    if len(klines) < 30:
        return None
    df = klines_to_df(klines)
    closes = df["close"]

    upper, middle, lower = bollinger_bands(
        closes,
        period=cfg.get("bb_period", 20),
        std_dev=cfg.get("bb_std", 2.0),
    )

    price = closes.iloc[-1]
    prev_price = closes.iloc[-2]
    low_band = lower.iloc[-1]
    up_band = upper.iloc[-1]

    # El precio estaba por debajo de la banda inferior y ahora rebota
    if prev_price < lower.iloc[-2] and price > low_band:
        logger.info("Bollinger → BUY | precio=%.4f banda_inferior=%.4f", price, low_band)
        return "BUY"

    # El precio toca o supera la banda superior
    if price >= up_band:
        logger.info("Bollinger → SELL | precio=%.4f banda_superior=%.4f", price, up_band)
        return "SELL"

    return None


# ------------------------------------------------------------------ #
#  ESTRATEGIA 3: EMA Crossover (9/21)                                 #
# ------------------------------------------------------------------ #
def strategy_ema_crossover(klines, cfg):
    """
    Compra en cruce alcista EMA9 > EMA21.
    Vende en cruce bajista EMA9 < EMA21.
    """
    if len(klines) < 30:
        return None
    df = klines_to_df(klines)
    closes = df["close"]

    ema9 = ema(closes, 9)
    ema21 = ema(closes, 21)

    if ema9.iloc[-2] < ema21.iloc[-2] and ema9.iloc[-1] > ema21.iloc[-1]:
        logger.info("EMA Crossover → BUY")
        return "BUY"

    if ema9.iloc[-2] > ema21.iloc[-2] and ema9.iloc[-1] < ema21.iloc[-1]:
        logger.info("EMA Crossover → SELL")
        return "SELL"

    return None


# ------------------------------------------------------------------ #
#  ESTRATEGIA 4: RSI + Bollinger (combinada)                          #
# ------------------------------------------------------------------ #
def strategy_rsi_bollinger(klines, cfg):
    """
    Compra cuando RSI < 35 Y precio toca banda inferior.
    Vende cuando RSI > 65 Y precio toca banda superior.
    """
    if len(klines) < 30:
        return None
    df = klines_to_df(klines)
    closes = df["close"]

    rsi_vals = rsi(closes, period=cfg.get("rsi_period", 14))
    upper, middle, lower = bollinger_bands(
        closes,
        period=cfg.get("bb_period", 20),
        std_dev=cfg.get("bb_std", 2.0),
    )

    current_rsi = rsi_vals.iloc[-1]
    price = closes.iloc[-1]

    if current_rsi < 35 and price <= lower.iloc[-1] * 1.005:
        logger.info("RSI+Bollinger → BUY | RSI=%.2f precio=%.4f", current_rsi, price)
        return "BUY"

    if current_rsi > 65 and price >= upper.iloc[-1] * 0.995:
        logger.info("RSI+Bollinger → SELL | RSI=%.2f precio=%.4f", current_rsi, price)
        return "SELL"

    return None


STRATEGY_MAP = {
    "RSI_MACD": strategy_rsi_macd,
    "BOLLINGER": strategy_bollinger,
    "EMA_CROSSOVER": strategy_ema_crossover,
    "RSI_BOLLINGER": strategy_rsi_bollinger,
}


def get_signal(strategy_name, klines, cfg):
    fn = STRATEGY_MAP.get(strategy_name)
    if fn is None:
        logger.warning("Estrategia desconocida: %s", strategy_name)
        return None
    try:
        return fn(klines, cfg)
    except Exception as e:
        logger.error("Error ejecutando estrategia %s: %s", strategy_name, e)
        return None


def get_indicators(klines, cfg=None):
    """Retorna indicadores actuales para el dashboard."""
    if not cfg:
        cfg = {}
    if len(klines) < 30:
        return {}
    df = klines_to_df(klines)
    closes = df["close"]

    rsi_vals = rsi(closes, 14)
    macd_l, signal_l, hist = macd(closes, 12, 26, 9)
    upper, middle, lower = bollinger_bands(closes, 20, 2.0)
    ema9_vals = ema(closes, 9)
    ema21_vals = ema(closes, 21)

    return {
        "price": round(closes.iloc[-1], 4),
        "rsi": round(rsi_vals.iloc[-1], 2),
        "macd": round(macd_l.iloc[-1], 6),
        "macd_signal": round(signal_l.iloc[-1], 6),
        "macd_hist": round(hist.iloc[-1], 6),
        "bb_upper": round(upper.iloc[-1], 4),
        "bb_middle": round(middle.iloc[-1], 4),
        "bb_lower": round(lower.iloc[-1], 4),
        "ema9": round(ema9_vals.iloc[-1], 4),
        "ema21": round(ema21_vals.iloc[-1], 4),
    }
