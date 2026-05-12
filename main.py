"""
Bot-Tradeo — Punto de entrada principal.
Inicia la aplicación Flask y el scheduler del bot en background.
"""
import os
import logging
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

from web.app import create_app
from database.models import User, BotConfig, db
from bot.trading_bot import run_bot_cycle

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("logs/bot.log"),
    ],
)
logger = logging.getLogger(__name__)

app = create_app()


def scheduled_trading_cycle():
    """Ejecuta el ciclo de trading para todos los usuarios con bot activo."""
    with app.app_context():
        active_users = User.query.filter_by(bot_active=True).all()
        for user in active_users:
            bot_cfg = BotConfig.query.filter_by(user_id=user.id).first()
            if bot_cfg and bot_cfg.binance_api_key:
                try:
                    run_bot_cycle(user.id, app)
                except Exception as e:
                    logger.error("Error en ciclo de usuario %s: %s", user.id, e)


def start_scheduler():
    scheduler = BackgroundScheduler()
    # Ejecutar cada 15 minutos (sincronizado con velas de 15m)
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
    scheduler = start_scheduler()
    port = int(os.getenv("PORT", 5000))
    debug = os.getenv("FLASK_ENV", "production") == "development"
    logger.info("Bot-Tradeo iniciando en puerto %s", port)
    try:
        app.run(host="0.0.0.0", port=port, debug=debug, use_reloader=False)
    finally:
        scheduler.shutdown()
