import logging
from binance.client import Client
from binance.exceptions import BinanceAPIException
from config import Config

logger = logging.getLogger(__name__)


def get_client(api_key=None, api_secret=None):
    key = api_key or Config.BINANCE_API_KEY
    secret = api_secret or Config.BINANCE_API_SECRET
    client = Client(key, secret, testnet=Config.BINANCE_TESTNET)
    return client


def get_account_balance(client, asset="USDT"):
    try:
        account = client.get_account()
        for b in account["balances"]:
            if b["asset"] == asset:
                return float(b["free"])
        return 0.0
    except BinanceAPIException as e:
        logger.error("Error obteniendo balance: %s", e)
        return 0.0


def get_all_balances(client):
    try:
        account = client.get_account()
        return {
            b["asset"]: {"free": float(b["free"]), "locked": float(b["locked"])}
            for b in account["balances"]
            if float(b["free"]) > 0 or float(b["locked"]) > 0
        }
    except BinanceAPIException as e:
        logger.error("Error obteniendo balances: %s", e)
        return {}


def get_symbol_price(client, symbol):
    try:
        ticker = client.get_symbol_ticker(symbol=symbol)
        return float(ticker["price"])
    except BinanceAPIException as e:
        logger.error("Error obteniendo precio de %s: %s", symbol, e)
        return None


def get_klines(client, symbol, interval=Client.KLINE_INTERVAL_15MINUTE, limit=200):
    try:
        klines = client.get_klines(symbol=symbol, interval=interval, limit=limit)
        return [
            {
                "open_time": k[0],
                "open": float(k[1]),
                "high": float(k[2]),
                "low": float(k[3]),
                "close": float(k[4]),
                "volume": float(k[5]),
            }
            for k in klines
        ]
    except BinanceAPIException as e:
        logger.error("Error obteniendo klines de %s: %s", symbol, e)
        return []


def place_market_buy(client, symbol, quantity):
    try:
        order = client.order_market_buy(symbol=symbol, quantity=quantity)
        logger.info("Orden BUY ejecutada: %s", order)
        return order
    except BinanceAPIException as e:
        logger.error("Error colocando orden BUY en %s: %s", symbol, e)
        return None


def place_market_sell(client, symbol, quantity):
    try:
        order = client.order_market_sell(symbol=symbol, quantity=quantity)
        logger.info("Orden SELL ejecutada: %s", order)
        return order
    except BinanceAPIException as e:
        logger.error("Error colocando orden SELL en %s: %s", symbol, e)
        return None


def get_symbol_info(client, symbol):
    try:
        info = client.get_symbol_info(symbol)
        return info
    except BinanceAPIException as e:
        logger.error("Error obteniendo info de %s: %s", symbol, e)
        return None


def calculate_quantity(client, symbol, usdt_amount, price):
    """Calcula la cantidad correcta respetando los filtros de Binance (stepSize)."""
    try:
        info = get_symbol_info(client, symbol)
        if not info:
            return None
        step_size = None
        min_qty = None
        for f in info["filters"]:
            if f["filterType"] == "LOT_SIZE":
                step_size = float(f["stepSize"])
                min_qty = float(f["minQty"])
                break
        if step_size is None:
            return None
        raw_qty = usdt_amount / price
        # Redondear al stepSize más cercano hacia abajo
        precision = len(str(step_size).rstrip("0").split(".")[-1]) if "." in str(step_size) else 0
        qty = round(raw_qty - (raw_qty % step_size), precision)
        if qty < min_qty:
            return None
        return qty
    except Exception as e:
        logger.error("Error calculando cantidad: %s", e)
        return None


def get_open_orders(client, symbol=None):
    try:
        if symbol:
            return client.get_open_orders(symbol=symbol)
        return client.get_open_orders()
    except BinanceAPIException as e:
        logger.error("Error obteniendo órdenes abiertas: %s", e)
        return []


def cancel_order(client, symbol, order_id):
    try:
        return client.cancel_order(symbol=symbol, orderId=order_id)
    except BinanceAPIException as e:
        logger.error("Error cancelando orden %s: %s", order_id, e)
        return None


def get_24h_ticker(client, symbol):
    try:
        return client.get_ticker(symbol=symbol)
    except BinanceAPIException as e:
        logger.error("Error obteniendo ticker 24h de %s: %s", symbol, e)
        return None


def get_deposit_address(client, coin, network=None):
    """Obtiene la dirección de depósito de Binance para una moneda."""
    try:
        params = {"coin": coin}
        if network:
            params["network"] = network
        result = client.get_deposit_address(**params)
        return result.get("address"), result.get("tag")
    except BinanceAPIException as e:
        logger.error("Error obteniendo dirección de depósito para %s: %s", coin, e)
        return None, None
