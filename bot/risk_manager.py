import logging

logger = logging.getLogger(__name__)


class RiskManager:
    def __init__(self, stop_loss_pct, take_profit_pct, trade_pct, min_balance):
        self.stop_loss_pct = stop_loss_pct / 100
        self.take_profit_pct = take_profit_pct / 100
        self.trade_pct = trade_pct / 100
        self.min_balance = min_balance

    def get_trade_amount(self, balance_usdt):
        if balance_usdt < self.min_balance:
            logger.warning("Balance %.2f USDT insuficiente (mínimo %.2f)", balance_usdt, self.min_balance)
            return 0
        return balance_usdt * self.trade_pct

    def get_stop_loss_price(self, entry_price, side):
        if side == "BUY":
            return round(entry_price * (1 - self.stop_loss_pct), 8)
        return round(entry_price * (1 + self.stop_loss_pct), 8)

    def get_take_profit_price(self, entry_price, side):
        if side == "BUY":
            return round(entry_price * (1 + self.take_profit_pct), 8)
        return round(entry_price * (1 - self.take_profit_pct), 8)

    def should_close_trade(self, trade, current_price):
        """Evalúa si la posición debe cerrarse por SL o TP."""
        if trade.side == "BUY":
            if current_price <= trade.stop_loss_price:
                return "stop_loss"
            if current_price >= trade.take_profit_price:
                return "take_profit"
        else:
            if current_price >= trade.stop_loss_price:
                return "stop_loss"
            if current_price <= trade.take_profit_price:
                return "take_profit"
        return None

    def calculate_profit(self, trade, exit_price):
        if trade.side == "BUY":
            profit_usdt = (exit_price - trade.entry_price) * trade.quantity
        else:
            profit_usdt = (trade.entry_price - exit_price) * trade.quantity
        profit_pct = (profit_usdt / (trade.entry_price * trade.quantity)) * 100
        return round(profit_usdt, 4), round(profit_pct, 2)
