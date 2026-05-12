"""
Gestión de depósitos en criptomonedas.
Las wallets se pueden obtener directamente de Binance (via API)
o usar wallets propias configuradas en .env.
"""
import os
import logging
import requests
from config import Config

logger = logging.getLogger(__name__)

# Wallets propias (alternativa a obtenerlas de Binance)
STATIC_WALLETS = {
    "BTC": os.getenv("WALLET_BTC", ""),
    "ETH": os.getenv("WALLET_ETH", ""),
    "USDT_TRC20": os.getenv("WALLET_USDT_TRC20", ""),
    "USDT_ERC20": os.getenv("WALLET_USDT_ERC20", ""),
    "BNB": os.getenv("WALLET_BNB", ""),
    "SOL": os.getenv("WALLET_SOL", ""),
}

# Precio aproximado de conversión por red
CRYPTO_USD_APIS = {
    "BTC": "https://api.binance.com/api/v3/ticker/price?symbol=BTCUSDT",
    "ETH": "https://api.binance.com/api/v3/ticker/price?symbol=ETHUSDT",
    "BNB": "https://api.binance.com/api/v3/ticker/price?symbol=BNBUSDT",
    "SOL": "https://api.binance.com/api/v3/ticker/price?symbol=SOLUSDT",
}


def get_wallet_address(coin):
    """Retorna la dirección de wallet para la moneda dada."""
    address = STATIC_WALLETS.get(coin.upper(), "")
    if not address:
        logger.warning("No hay wallet configurada para %s", coin)
    return address


def get_crypto_price_usd(coin):
    """Obtiene el precio en USD de una cripto via API pública de Binance."""
    url = CRYPTO_USD_APIS.get(coin.upper())
    if not url:
        # Para USDT el precio es 1
        if coin.upper() in ("USDT", "USDT_TRC20", "USDT_ERC20"):
            return 1.0
        return None
    try:
        resp = requests.get(url, timeout=5)
        data = resp.json()
        return float(data["price"])
    except Exception as e:
        logger.error("Error obteniendo precio de %s: %s", coin, e)
        return None


def usd_to_crypto(amount_usd, coin):
    """Convierte USD a la cantidad de cripto correspondiente."""
    price = get_crypto_price_usd(coin)
    if price is None or price == 0:
        return None
    return round(amount_usd / price, 8)


def verify_btc_transaction(tx_hash, expected_address, min_amount_btc):
    """
    Verifica una transacción BTC via Blockstream API (pública, sin API key).
    Retorna (confirmado, cantidad_btc).
    """
    try:
        url = f"https://blockstream.info/api/tx/{tx_hash}"
        resp = requests.get(url, timeout=10)
        if resp.status_code != 200:
            return False, 0
        tx = resp.json()
        total_received = 0
        for output in tx.get("vout", []):
            addr = output.get("scriptpubkey_address", "")
            if addr == expected_address:
                total_received += output.get("value", 0)  # en satoshis
        amount_btc = total_received / 1e8
        confirmed = tx.get("status", {}).get("confirmed", False)
        return confirmed and amount_btc >= min_amount_btc, amount_btc
    except Exception as e:
        logger.error("Error verificando TX BTC %s: %s", tx_hash, e)
        return False, 0


def verify_eth_transaction(tx_hash, expected_address, min_amount_eth):
    """
    Verifica una transacción ETH via Etherscan API pública.
    Retorna (confirmado, cantidad_eth).
    """
    try:
        api_key = os.getenv("ETHERSCAN_API_KEY", "")
        url = (
            f"https://api.etherscan.io/api?module=proxy&action=eth_getTransactionByHash"
            f"&txhash={tx_hash}&apikey={api_key}"
        )
        resp = requests.get(url, timeout=10)
        data = resp.json()
        tx = data.get("result", {})
        if not tx:
            return False, 0

        to_addr = (tx.get("to") or "").lower()
        if to_addr != expected_address.lower():
            return False, 0

        value_wei = int(tx.get("value", "0x0"), 16)
        amount_eth = value_wei / 1e18

        # Verificar confirmaciones
        block_number = tx.get("blockNumber")
        confirmed = block_number is not None
        return confirmed and amount_eth >= min_amount_eth, amount_eth
    except Exception as e:
        logger.error("Error verificando TX ETH %s: %s", tx_hash, e)
        return False, 0


def verify_usdt_trc20_transaction(tx_hash, expected_address, min_amount_usdt):
    """
    Verifica transacciones USDT en TRC20 via TronScan API.
    """
    try:
        url = f"https://apilist.tronscanapi.com/api/transaction-info?hash={tx_hash}"
        resp = requests.get(url, timeout=10)
        data = resp.json()

        confirmed = data.get("confirmed", False)
        token_transfers = data.get("tokenTransferInfo", {})

        amount = 0
        if token_transfers:
            to_addr = token_transfers.get("to_address", "")
            amount_raw = token_transfers.get("amount_str", "0")
            decimals = token_transfers.get("decimals", 6)
            if to_addr == expected_address:
                amount = int(amount_raw) / (10 ** decimals)

        return confirmed and amount >= min_amount_usdt, amount
    except Exception as e:
        logger.error("Error verificando TX USDT TRC20 %s: %s", tx_hash, e)
        return False, 0


def get_deposit_info(coin, amount_usd):
    """Retorna información completa para realizar un depósito en cripto."""
    address = get_wallet_address(coin)
    crypto_amount = usd_to_crypto(amount_usd, coin)
    price = get_crypto_price_usd(coin)

    return {
        "coin": coin,
        "address": address,
        "amount_usd": amount_usd,
        "crypto_amount": crypto_amount,
        "price_usd": price,
        "network": _get_network(coin),
        "confirmations_needed": _get_confirmations(coin),
    }


def _get_network(coin):
    networks = {
        "BTC": "Bitcoin (BTC)",
        "ETH": "Ethereum (ERC-20)",
        "USDT_TRC20": "TRON (TRC-20)",
        "USDT_ERC20": "Ethereum (ERC-20)",
        "BNB": "BNB Smart Chain (BEP-20)",
        "SOL": "Solana (SOL)",
    }
    return networks.get(coin.upper(), coin)


def _get_confirmations(coin):
    confirmations = {
        "BTC": 3,
        "ETH": 12,
        "USDT_TRC20": 20,
        "USDT_ERC20": 12,
        "BNB": 15,
        "SOL": 32,
    }
    return confirmations.get(coin.upper(), 12)
