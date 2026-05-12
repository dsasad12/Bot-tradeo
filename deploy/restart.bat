@echo off
echo Reiniciando Bot-Tradeo...
nssm restart BotTradeo
nssm restart NginxBotTradeo
echo.
echo Servicios reiniciados.
echo Para ver logs: type C:\Bot-Tradeo\logs\bot.log
pause
