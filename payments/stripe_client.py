import stripe
import logging
from config import Config

logger = logging.getLogger(__name__)


def _configure():
    stripe.api_key = Config.STRIPE_SECRET_KEY


def create_checkout_session(amount_usd, success_url, cancel_url, user_id, metadata=None):
    """Crea una sesión de pago Stripe Checkout. Retorna (session_url, session_id)."""
    _configure()
    try:
        session = stripe.checkout.Session.create(
            payment_method_types=["card"],
            line_items=[{
                "price_data": {
                    "currency": "usd",
                    "product_data": {
                        "name": "Depósito Bot-Tradeo",
                        "description": "Recarga de saldo para operar en el mercado cripto",
                    },
                    "unit_amount": int(amount_usd * 100),  # Stripe usa centavos
                },
                "quantity": 1,
            }],
            mode="payment",
            success_url=success_url + "?session_id={CHECKOUT_SESSION_ID}",
            cancel_url=cancel_url,
            metadata={"user_id": str(user_id), **(metadata or {})},
        )
        logger.info("Sesión Stripe creada: %s para usuario %s", session.id, user_id)
        return session.url, session.id
    except stripe.error.StripeError as e:
        logger.error("Error creando sesión Stripe: %s", e)
        return None, None


def retrieve_session(session_id):
    """Recupera una sesión de Stripe para verificar el pago."""
    _configure()
    try:
        session = stripe.checkout.Session.retrieve(session_id)
        return {
            "id": session.id,
            "payment_status": session.payment_status,
            "amount_total": session.amount_total / 100,
            "currency": session.currency,
            "customer_email": session.customer_details.email if session.customer_details else None,
            "metadata": session.metadata,
            "payment_intent": session.payment_intent,
        }
    except stripe.error.StripeError as e:
        logger.error("Error recuperando sesión Stripe %s: %s", session_id, e)
        return None


def verify_webhook(payload, sig_header):
    """Verifica la firma del webhook de Stripe. Retorna el evento o None."""
    _configure()
    try:
        event = stripe.Webhook.construct_event(
            payload, sig_header, Config.STRIPE_WEBHOOK_SECRET
        )
        return event
    except (ValueError, stripe.error.SignatureVerificationError) as e:
        logger.error("Webhook Stripe inválido: %s", e)
        return None


def create_payment_intent(amount_usd, user_id):
    """Alternativa directa: crea un PaymentIntent de Stripe."""
    _configure()
    try:
        intent = stripe.PaymentIntent.create(
            amount=int(amount_usd * 100),
            currency="usd",
            metadata={"user_id": str(user_id)},
        )
        return intent.client_secret, intent.id
    except stripe.error.StripeError as e:
        logger.error("Error creando PaymentIntent: %s", e)
        return None, None


def refund_charge(payment_intent_id, amount_usd=None):
    """Realiza un reembolso."""
    _configure()
    try:
        params = {"payment_intent": payment_intent_id}
        if amount_usd:
            params["amount"] = int(amount_usd * 100)
        refund = stripe.Refund.create(**params)
        logger.info("Reembolso Stripe creado: %s", refund.id)
        return True, refund.id
    except stripe.error.StripeError as e:
        logger.error("Error en reembolso Stripe: %s", e)
        return False, None
