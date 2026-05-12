"""
Punto de entrada WSGI para producción en Windows Server 2022.
Usa waitress como servidor (100% compatible con Windows, sin dependencias C UNIX).

Uso:
    python wsgi.py
"""
import os
import logging
from waitress import serve
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

from web.app import create_app
from database.models import User, BotConfig
from bot.trading_bot import run_bot_cycle

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("logs/bot.log", encoding="utf-8"),
    ],
)
logger = logging.getLogger(__name__)

app = create_app()

# Ajustar esquema HTTPS si el dominio está configurado
if os.getenv("USE_HTTPS", "false").lower() == "true":
    from werkzeug.middleware.proxy_fix import ProxyFix
    # ProxyFix confía en los headers X-Forwarded-* que pone Nginx
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)


def scheduled_trading_cycle():
    """Ciclo de trading automático para todos los usuarios activos."""
    with app.app_context():
        active_users = User.query.filter_by(bot_active=True).all()
        for user in active_users:
            bot_cfg = BotConfig.query.filter_by(user_id=user.id).first()
            if bot_cfg and bot_cfg.binance_api_key:
                try:
                    run_bot_cycle(user.id, app)
                except Exception as e:
                    logger.error("Error en ciclo usuario %s: %s", user.id, e)


def start_scheduler():
    scheduler = BackgroundScheduler(timezone="UTC")
    scheduler.add_job(
        scheduled_trading_cycle,
        trigger=IntervalTrigger(minutes=15),
        id="trading_cycle",
        name="Bot Trading Cycle",
        replace_existing=True,
    )
    scheduler.start()
    logger.info("Scheduler iniciado — ciclos cada 15 minutos")
    return scheduler


if __name__ == "__main__":
    host = "127.0.0.1"   # Nginx se conecta a localhost; nunca exponer waitress directo
    port = int(os.getenv("APP_PORT", "8000"))
    threads = int(os.getenv("WAITRESS_THREADS", "8"))

    scheduler = start_scheduler()
    logger.info("Bot-Tradeo iniciando en %s:%s (%s hilos)", host, port, threads)

    try:
        serve(
            app,
            host=host,
            port=port,
            threads=threads,
            channel_timeout=120,
            connection_limit=500,
            cleanup_interval=30,
            expose_tracebacks=False,
            ident="Bot-Tradeo",
        )
    finally:
        scheduler.shutdown()
        logger.info("Bot-Tradeo detenido.")
