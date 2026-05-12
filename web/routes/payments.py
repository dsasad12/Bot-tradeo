import logging
from datetime import datetime
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, current_app
from flask_login import login_required, current_user
from database.models import db, Deposit
from payments.paypal_client import create_payment, execute_payment
from payments.stripe_client import create_checkout_session, retrieve_session, verify_webhook
from payments.crypto_deposits import get_deposit_info, verify_btc_transaction, verify_eth_transaction, verify_usdt_trc20_transaction

logger = logging.getLogger(__name__)
payments_bp = Blueprint("payments", __name__)

MIN_DEPOSIT = 10.0
MAX_DEPOSIT = 50000.0


def _validate_amount(amount_str):
    try:
        amount = float(amount_str)
        if amount < MIN_DEPOSIT:
            return None, f"El monto mínimo es ${MIN_DEPOSIT:.0f} USD."
        if amount > MAX_DEPOSIT:
            return None, f"El monto máximo es ${MAX_DEPOSIT:,.0f} USD."
        return amount, None
    except (ValueError, TypeError):
        return None, "Monto inválido."


@payments_bp.route("/deposit")
@login_required
def deposit():
    deposits = (
        Deposit.query.filter_by(user_id=current_user.id)
        .order_by(Deposit.created_at.desc())
        .limit(20)
        .all()
    )
    return render_template("payments/deposit.html", deposits=deposits)


# ------------------------------------------------------------------ #
#  PAYPAL                                                              #
# ------------------------------------------------------------------ #
@payments_bp.route("/deposit/paypal", methods=["POST"])
@login_required
def paypal_create():
    amount, err = _validate_amount(request.form.get("amount"))
    if err:
        flash(err, "danger")
        return redirect(url_for("payments.deposit"))

    return_url = url_for("payments.paypal_execute", _external=True)
    cancel_url = url_for("payments.deposit", _external=True)

    approval_url, payment_id = create_payment(amount, return_url, cancel_url)
    if not approval_url:
        flash("Error al crear el pago con PayPal. Inténtalo de nuevo.", "danger")
        return redirect(url_for("payments.deposit"))

    # Guardar depósito pendiente
    deposit = Deposit(
        user_id=current_user.id,
        amount_usdt=amount,
        method="paypal",
        status="pending",
        external_id=payment_id,
    )
    db.session.add(deposit)
    db.session.commit()

    return redirect(approval_url)


@payments_bp.route("/deposit/paypal/execute")
@login_required
def paypal_execute():
    payment_id = request.args.get("paymentId")
    payer_id = request.args.get("PayerID")

    if not payment_id or not payer_id:
        flash("Pago cancelado o inválido.", "warning")
        return redirect(url_for("payments.deposit"))

    deposit = Deposit.query.filter_by(external_id=payment_id, user_id=current_user.id).first()
    if not deposit:
        flash("Depósito no encontrado.", "danger")
        return redirect(url_for("payments.deposit"))

    success, payment = execute_payment(payment_id, payer_id)
    if success:
        deposit.status = "completed"
        deposit.completed_at = datetime.utcnow()
        current_user.balance_usdt += deposit.amount_usdt
        db.session.commit()
        flash(f"¡Depósito de ${deposit.amount_usdt:.2f} USDT completado con éxito!", "success")
    else:
        deposit.status = "failed"
        db.session.commit()
        flash("El pago con PayPal no se pudo completar.", "danger")

    return redirect(url_for("dashboard.home"))


# ------------------------------------------------------------------ #
#  STRIPE                                                              #
# ------------------------------------------------------------------ #
@payments_bp.route("/deposit/stripe", methods=["POST"])
@login_required
def stripe_create():
    amount, err = _validate_amount(request.form.get("amount"))
    if err:
        flash(err, "danger")
        return redirect(url_for("payments.deposit"))

    success_url = url_for("payments.stripe_success", _external=True)
    cancel_url = url_for("payments.deposit", _external=True)

    session_url, session_id = create_checkout_session(amount, success_url, cancel_url, current_user.id)
    if not session_url:
        flash("Error al crear el pago con Stripe.", "danger")
        return redirect(url_for("payments.deposit"))

    deposit = Deposit(
        user_id=current_user.id,
        amount_usdt=amount,
        method="stripe",
        status="pending",
        external_id=session_id,
    )
    db.session.add(deposit)
    db.session.commit()

    return redirect(session_url)


@payments_bp.route("/deposit/stripe/success")
@login_required
def stripe_success():
    session_id = request.args.get("session_id")
    if not session_id:
        flash("Sesión de pago inválida.", "danger")
        return redirect(url_for("payments.deposit"))

    session_data = retrieve_session(session_id)
    if not session_data or session_data.get("payment_status") != "paid":
        flash("El pago no fue completado.", "warning")
        return redirect(url_for("payments.deposit"))

    deposit = Deposit.query.filter_by(external_id=session_id, user_id=current_user.id).first()
    if deposit and deposit.status == "pending":
        deposit.status = "completed"
        deposit.completed_at = datetime.utcnow()
        current_user.balance_usdt += deposit.amount_usdt
        db.session.commit()
        flash(f"¡Depósito de ${deposit.amount_usdt:.2f} USDT completado con Stripe!", "success")
    elif deposit and deposit.status == "completed":
        flash("Este pago ya fue procesado anteriormente.", "info")

    return redirect(url_for("dashboard.home"))


@payments_bp.route("/webhooks/stripe", methods=["POST"])
def stripe_webhook():
    payload = request.get_data()
    sig_header = request.headers.get("Stripe-Signature")
    event = verify_webhook(payload, sig_header)
    if not event:
        return jsonify({"error": "Invalid signature"}), 400

    if event["type"] == "checkout.session.completed":
        session_obj = event["data"]["object"]
        session_id = session_obj["id"]
        user_id = int(session_obj.get("metadata", {}).get("user_id", 0))
        deposit = Deposit.query.filter_by(external_id=session_id, user_id=user_id).first()
        if deposit and deposit.status == "pending":
            deposit.status = "completed"
            deposit.completed_at = datetime.utcnow()
            user = deposit.user
            if user:
                user.balance_usdt += deposit.amount_usdt
            db.session.commit()
            logger.info("Depósito Stripe completado via webhook: %s", session_id)

    return jsonify({"status": "ok"}), 200


# ------------------------------------------------------------------ #
#  CRIPTOMONEDAS                                                       #
# ------------------------------------------------------------------ #
@payments_bp.route("/deposit/crypto", methods=["GET", "POST"])
@login_required
def crypto_deposit():
    if request.method == "POST":
        coin = request.form.get("coin", "BTC").upper()
        amount, err = _validate_amount(request.form.get("amount"))
        if err:
            flash(err, "danger")
            return redirect(url_for("payments.deposit"))

        info = get_deposit_info(coin, amount)
        if not info["address"]:
            flash(f"No hay wallet configurada para {coin}. Contacta soporte.", "warning")
            return redirect(url_for("payments.deposit"))

        deposit = Deposit(
            user_id=current_user.id,
            amount_usdt=amount,
            method=f"crypto_{coin.lower()}",
            status="pending",
            wallet_address=info["address"],
            notes=f"Enviar {info['crypto_amount']} {coin} a la dirección indicada",
        )
        db.session.add(deposit)
        db.session.commit()

        return render_template("payments/crypto_detail.html", info=info, deposit=deposit)

    return redirect(url_for("payments.deposit"))


@payments_bp.route("/deposit/crypto/verify/<int:deposit_id>", methods=["POST"])
@login_required
def verify_crypto(deposit_id):
    deposit = Deposit.query.filter_by(id=deposit_id, user_id=current_user.id).first_or_404()
    tx_hash = request.form.get("tx_hash", "").strip()

    if not tx_hash:
        flash("Introduce el hash de la transacción.", "warning")
        return redirect(url_for("payments.deposit"))

    if deposit.status == "completed":
        flash("Este depósito ya fue verificado.", "info")
        return redirect(url_for("payments.deposit"))

    coin = deposit.method.replace("crypto_", "").upper()
    confirmed = False
    amount_received = 0

    if coin == "BTC":
        confirmed, amount_received = verify_btc_transaction(
            tx_hash, deposit.wallet_address, deposit.amount_usdt / 50000
        )
    elif coin == "ETH":
        confirmed, amount_received = verify_eth_transaction(
            tx_hash, deposit.wallet_address, deposit.amount_usdt / 3000
        )
    elif coin in ("USDT_TRC20", "USDT"):
        confirmed, amount_received = verify_usdt_trc20_transaction(
            tx_hash, deposit.wallet_address, deposit.amount_usdt
        )
    else:
        flash("Verificación automática no disponible. Contacta soporte.", "info")
        deposit.tx_hash = tx_hash
        db.session.commit()
        return redirect(url_for("payments.deposit"))

    deposit.tx_hash = tx_hash
    if confirmed:
        deposit.status = "completed"
        deposit.completed_at = datetime.utcnow()
        current_user.balance_usdt += deposit.amount_usdt
        db.session.commit()
        flash(f"¡Depósito cripto de ${deposit.amount_usdt:.2f} USDT confirmado!", "success")
    else:
        flash("La transacción aún no está confirmada. Inténtalo en unos minutos.", "warning")
        db.session.commit()

    return redirect(url_for("payments.deposit"))
