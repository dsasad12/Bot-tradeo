@echo off
echo === Estado de servicios Bot-Tradeo ===
echo.
echo [Bot (Waitress)]
nssm status BotTradeo
echo.
echo [Nginx (Proxy SSL)]
nssm status NginxBotTradeo
echo.
echo === Ultimas lineas del log ===
type C:\Bot-Tradeo\logs\bot.log 2>nul | more +100
echo.
pause
