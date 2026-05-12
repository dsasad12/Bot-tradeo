# Bot-Tradeo

Bot de trading automatizado 100% funcional con integración de Binance, PayPal, Stripe y criptomonedas.

## Requisitos

- Python 3.10+
- Cuenta en Binance con API Key (modo Spot Trading)
- Cuenta PayPal Business (para recibir depósitos)
- Cuenta Stripe (para pagos con tarjeta)

## Instalación

```bash
# 1. Instalar dependencias
pip install -r requirements.txt

# 2. Configurar variables de entorno
cp .env.example .env
# Editar .env con tus claves reales

# 3. Iniciar el bot
python main.py
```

## Configuración mínima (.env)

```
BINANCE_API_KEY=tu_key
BINANCE_API_SECRET=tu_secret
PAYPAL_CLIENT_ID=tu_id
PAYPAL_CLIENT_SECRET=tu_secret
STRIPE_SECRET_KEY=sk_live_...
STRIPE_PUBLISHABLE_KEY=pk_live_...
ADMIN_EMAIL=tu@email.com
ADMIN_PASSWORD=tu_contraseña
```

## Para depósitos cripto, añade las wallets en .env:

```
WALLET_BTC=tu_direccion_btc
WALLET_ETH=tu_direccion_eth
WALLET_USDT_TRC20=tu_direccion_tron
WALLET_USDT_ERC20=tu_direccion_eth
WALLET_BNB=tu_direccion_bnb
WALLET_SOL=tu_direccion_sol
```

## Acceder al dashboard

Abre `http://localhost:5000` en tu navegador.

## Estrategias disponibles

| Estrategia | Descripción |
|---|---|
| RSI + MACD | Combina RSI de sobreventa con cruce alcista de MACD |
| Bollinger Bands | Opera rebotes en bandas de Bollinger |
| EMA Crossover | Cruce de medias móviles exponenciales 9/21 |
| RSI + Bollinger | Doble confirmación de RSI y Bollinger |

## Métodos de depósito

- **PayPal** — Acreditación inmediata
- **Stripe** — Visa, Mastercard, Amex y otras tarjetas
- **Bitcoin (BTC)** — Red Bitcoin
- **Ethereum (ETH)** — Red Ethereum
- **USDT TRC-20** — Red Tron (comisiones bajas)
- **USDT ERC-20** — Red Ethereum
- **BNB** — BNB Smart Chain
- **Solana (SOL)** — Red Solana

## Aviso de riesgo

El trading de criptomonedas conlleva riesgo de pérdida de capital.
Ningún bot garantiza ganancias. Opera solo con dinero que puedas permitirte perder.
