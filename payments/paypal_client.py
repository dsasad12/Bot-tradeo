import paypalrestsdk
import logging
from config import Config

logger = logging.getLogger(__name__)


def _configure():
    paypalrestsdk.configure({
        "mode": Config.PAYPAL_MODE,
        "client_id": Config.PAYPAL_CLIENT_ID,
        "client_secret": Config.PAYPAL_CLIENT_SECRET,
    })


def create_payment(amount_usd, return_url, cancel_url, description="Depósito Bot-Tradeo"):
    """Crea un pago PayPal y retorna (approval_url, payment_id)."""
    _configure()
    payment = paypalrestsdk.Payment({
        "intent": "sale",
        "payer": {"payment_method": "paypal"},
        "redirect_urls": {
            "return_url": return_url,
            "cancel_url": cancel_url,
        },
        "transactions": [{
            "item_list": {
                "items": [{
                    "name": description,
                    "sku": "deposit",
                    "price": f"{amount_usd:.2f}",
                    "currency": "USD",
                    "quantity": 1,
                }]
            },
            "amount": {
                "total": f"{amount_usd:.2f}",
                "currency": "USD",
            },
            "description": description,
        }],
    })

    if payment.create():
        approval_url = next(
            (link.href for link in payment.links if link.rel == "approval_url"),
            None,
        )
        logger.info("Pago PayPal creado: %s", payment.id)
        return approval_url, payment.id
    else:
        logger.error("Error creando pago PayPal: %s", payment.error)
        return None, None


def execute_payment(payment_id, payer_id):
    """Ejecuta un pago PayPal tras la aprobación del usuario."""
    _configure()
    payment = paypalrestsdk.Payment.find(payment_id)
    if payment.execute({"payer_id": payer_id}):
        logger.info("Pago PayPal ejecutado exitosamente: %s", payment_id)
        return True, payment
    else:
        logger.error("Error ejecutando pago PayPal: %s", payment.error)
        return False, None


def get_payment_details(payment_id):
    """Obtiene los detalles de un pago PayPal."""
    _configure()
    try:
        payment = paypalrestsdk.Payment.find(payment_id)
        return {
            "id": payment.id,
            "state": payment.state,
            "amount": payment.transactions[0].amount.total,
            "currency": payment.transactions[0].amount.currency,
            "payer_email": payment.payer.payer_info.email if payment.payer.payer_info else None,
        }
    except Exception as e:
        logger.error("Error obteniendo detalles del pago %s: %s", payment_id, e)
        return None


def refund_payment(sale_id, amount_usd=None):
    """Realiza un reembolso de un pago."""
    _configure()
    try:
        sale = paypalrestsdk.Sale.find(sale_id)
        refund_data = {}
        if amount_usd:
            refund_data["amount"] = {"total": f"{amount_usd:.2f}", "currency": "USD"}
        refund = sale.refund(refund_data)
        if refund.success():
            logger.info("Reembolso ejecutado: %s", sale_id)
            return True
        return False
    except Exception as e:
        logger.error("Error en reembolso %s: %s", sale_id, e)
        return False
