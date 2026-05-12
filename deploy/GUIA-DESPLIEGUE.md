# Bot-Tradeo — Guía de despliegue en Windows Server 2022

## Arquitectura

```
Internet
   │
   ▼ Puerto 443 (HTTPS)
┌──────────────────┐
│  Nginx (proxy)   │  ← Maneja SSL, redirige HTTP→HTTPS
└────────┬─────────┘
         │ Puerto 8000 (localhost)
         ▼
┌──────────────────┐
│  Waitress        │  ← Servidor WSGI Python (compatible Windows)
│  (Flask App)     │
└────────┬─────────┘
         │
         ▼
┌──────────────────┐
│  APScheduler     │  ← Ciclos de trading cada 15 min (en background)
│  + Binance API   │
└──────────────────┘
```

---

## PASO 0 — Antes de empezar

### En tu proveedor de DNS
Crea un **registro A** que apunte tu dominio a la IP de tu VPS:

```
Tipo: A
Host: @          (para tudominio.com)
Host: www        (para www.tudominio.com)
IP:   [IP de tu VPS]
TTL:  300
```

> La propagación DNS puede tardar de 5 minutos a 1 hora.

---

## PASO 1 — Subir el código al VPS

Conecta al VPS por RDP y abre **PowerShell como Administrador**.

```powershell
# Opción A: Clonar desde GitHub/GitLab
git clone https://github.com/TU_USUARIO/Bot-Tradeo C:\Bot-Tradeo

# Opción B: Copiar manualmente la carpeta Bot-Tradeo a C:\Bot-Tradeo
```

---

## PASO 2 — Instalación automática

```powershell
cd C:\Bot-Tradeo\deploy

# Ejecuta el instalador con tu dominio
.\1-install.ps1 -Domain "tudominio.com"
```

Este script instala automáticamente:
- Python 3.11
- Git
- Nginx para Windows
- NSSM (gestor de servicios)
- Todas las dependencias Python
- Servicios de Windows para el bot y Nginx
- Reglas de Firewall para puertos 80 y 443

---

## PASO 3 — Configurar las claves API

Edita el archivo `.env` que se creó en `C:\Bot-Tradeo\.env`:

```powershell
notepad C:\Bot-Tradeo\.env
```

Rellena **obligatoriamente**:
- `DOMAIN` = tu dominio real
- `SECRET_KEY` = cadena aleatoria (mínimo 32 chars)
- `BINANCE_API_KEY` y `BINANCE_API_SECRET`
- `PAYPAL_CLIENT_ID` y `PAYPAL_CLIENT_SECRET`
- `STRIPE_SECRET_KEY`, `STRIPE_PUBLISHABLE_KEY` y `STRIPE_WEBHOOK_SECRET`
- Las `WALLET_*` con tus direcciones cripto
- `ADMIN_EMAIL` y `ADMIN_PASSWORD`

Para generar una SECRET_KEY segura:
```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

---

## PASO 4 — Certificado SSL gratuito

```powershell
.\2-ssl.ps1 -Domain "tudominio.com" -Email "tu@email.com"
```

Este script:
1. Verifica que el DNS ya apunta al servidor
2. Descarga win-acme (cliente Let's Encrypt para Windows)
3. Obtiene el certificado SSL gratuito (válido 90 días)
4. Configura renovación automática cada lunes a las 3:00 AM

> Si el DNS aún no propagó, espera y vuelve a ejecutar.

---

## PASO 5 — Iniciar el bot

```powershell
.\3-start.ps1
```

Verifica que ambos servicios estén **RUNNING**:
- `BotTradeo` — la aplicación Python
- `NginxBotTradeo` — el proxy SSL

---

## PASO 6 — Configurar webhook de Stripe

En el dashboard de Stripe:
1. Ve a **Developers → Webhooks**
2. Haz clic en **Add endpoint**
3. URL del endpoint: `https://tudominio.com/webhooks/stripe`
4. Eventos a escuchar: `checkout.session.completed`
5. Copia el **Signing secret** y ponlo en `.env` como `STRIPE_WEBHOOK_SECRET`
6. Reinicia el bot: `.\restart.bat`

---

## PASO 7 — Verificar que todo funciona

```
https://tudominio.com          → Dashboard del bot
https://tudominio.com/login    → Inicio de sesión
https://tudominio.com/deposit  → Página de depósitos
```

El primer usuario creado es el **admin** (definido en `.env`).

---

## Gestión del bot

| Acción | Comando |
|--------|---------|
| Ver estado | `deploy\status.bat` |
| Ver logs en tiempo real | `deploy\logs.bat` |
| Reiniciar | `deploy\restart.bat` |
| Parar | `deploy\stop.bat` |
| Ver log de Nginx | `type C:\nginx\logs\error.log` |

---

## Solución de problemas

### El bot no arranca
```powershell
# Ver error detallado
type C:\Bot-Tradeo\logs\stderr.log

# Probar arranque manual
cd C:\Bot-Tradeo
python wsgi.py
```

### Nginx no arranca
```powershell
# Verificar configuración
C:\nginx\nginx.exe -t -c conf\nginx.conf

# Ver error
type C:\nginx\logs\error.log
```

### Error de certificado SSL
```powershell
# Volver a ejecutar el script SSL
cd C:\Bot-Tradeo\deploy
.\2-ssl.ps1 -Domain "tudominio.com" -Email "tu@email.com"
```

### Verificar que el puerto 80/443 está abierto
```powershell
# Desde otro equipo:
Test-NetConnection -ComputerName tudominio.com -Port 443
```

---

## Estructura de archivos en producción

```
C:\Bot-Tradeo\
├── .env                 ← Tus claves (NO subir a Git)
├── wsgi.py              ← Punto de entrada (waitress)
├── bot_tradeo.db        ← Base de datos SQLite
├── logs\
│   ├── bot.log          ← Log del bot
│   ├── stdout.log       ← Stdout del servicio
│   └── stderr.log       ← Errores del servicio
├── bot\                 ← Lógica de trading
├── payments\            ← PayPal, Stripe, Cripto
└── web\                 ← Dashboard Flask

C:\nginx\
├── nginx.exe
├── conf\nginx.conf      ← Configuración (con tu dominio)
├── ssl\tudominio.com\   ← Certificados SSL
└── logs\                ← Logs de acceso y errores
```
