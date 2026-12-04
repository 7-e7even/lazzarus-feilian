# lazzarus-dispatch — ラザルス · Librería Python de Despacho, Urgencia y RBAC

> **Autor:** Hayao Yoshimura (`ハヤオ・ヨシムラ`) — `yoshimura.hayao@gmail.com`  
> **Parte del ecosistema:** Project Lazarus (`lazZarus` / `ラザルス`)

Librería Python modular (cero dependencias externas de terceros; 100% biblioteca estándar de Python 3.10+) para enviar correos vía **Google / Gmail SMTP**, enrutar alertas a los desarrolladores (`Z77`, `Z1`–`Z7`) según **jerarquía de urgencia (`P0`–`P3`)** y permitir que sistemas multiagente (como **Scyfa** o cualquier orquestador interno) o el sitio web envíen mensajes bajo **niveles estrictos de permisos (RBAC)** y aprobación **Human-in-the-Loop (HITL)**.

---

## Niveles de Permisos (RBAC)

| Nivel | Enum | Qué puede hacer |
|---|---|---|
| `0` | `LEVEL_0_DRAFT_ONLY` | Solo genera y almacena borradores en memoria (`dry-run`); nunca transmite por SMTP. |
| `1` | `LEVEL_1_WEBSITE_INGRESS` | Reservado para `lazzarus_website` (`/api/contact`). Enruta consultas `P1`–`P3` al equipo interno; no puede emitir alertas `P0` ni correos externos arbitrarios. |
| `2` | `LEVEL_2_AGENT_INTERNAL` | Sistemas multiagente internos. Pueden alertar a desarrolladores en cualquier nivel (`P0`–`P3`) según categoría y urgencia; bloqueados para correos externos. |
| `3` | `LEVEL_3_AGENT_EXTERNAL_HITL` | Sistemas multiagente autorizados a enviar correos **a nombre de `Project Lazarus`** a destinatarios externos **solo si presentan un token HMAC `Human-in-the-Loop` válido y vigente** vinculado al destinatario y asunto exactos. |
| `4` | `LEVEL_4_ADMIN` | Operador administrador (`Z77`). Puede emitir tokens HITL, enviar correos externos directamente y despachar cualquier nivel de urgencia. |

---

## Matriz de Urgencia y Enrutamiento por Código `Z`

- **`P0_CRITICAL`**: Escala inmediatamente a `Z77` + `Z5` (Seguridad) + `Z1` (Operaciones) + especialistas de la categoría.
- **`P1_HIGH`**: Notifica a `Z77` + `Z1` + especialistas (ej. evaluación B2B de Scyfa -> `Z77`, `Z1`, `Z6`).
- **`P2_MEDIUM`**: Enruta por especialidad técnica (`ai_research` -> `Z7, Z77, Z6`; `platform_fullstack` -> `Z2, Z77`; `integrations` -> `Z4, Z77`; `security` -> `Z5, Z77, Z1`; `innovation` -> `Z3, Z77`).
- **`P3_LOW`**: Notificación de bajo ruido (`Z77` y especialista primario si aplica).

> **Regla OpSec:** Los correos reales de los integrantes nunca viven en el código fuente; se resuelven exclusivamente desde `LAZZARUS_DIRECTORY_JSON` o `LAZZARUS_EMAIL_<ZCODE>`.

---

## Instalación Local o Desde GitHub

```bash
cd ~/lazzarus/dispatch
pip install -e .
```

Desde otro proyecto Python (ej. orquestador multiagente de Scyfa):

```bash
pip install git+ssh://git@github.com/7-e7even/lazzarus-dispatch.git
```

---

## Ejemplo de Uso en Python (Multiagente + Alertas a Desarrolladores)

```python
from lazzarus_dispatch import (
    AlertCategory,
    CallerContext,
    DevAlertRequest,
    ExternalMessageRequest,
    LazarusDispatcher,
    PermissionLevel,
    Urgency,
)

dispatcher = LazarusDispatcher.from_env()  # Usa Gmail SMTP desde .env

# 1) Un agente interno envia alerta P0 de seguridad a Z77, Z5 y Z1
agent_internal = CallerContext(
    caller_id="scyfa-monitor",
    permission_level=PermissionLevel.LEVEL_2_AGENT_INTERNAL,
    source_system="scyfa-multiagent",
)

dispatcher.send_dev_alert(
    agent_internal,
    DevAlertRequest(
        title="Anomalia detectada en pasarela de audio",
        body="Se supero el umbral de intentos fallidos de verificacion acustica.",
        urgency=Urgency.P0_CRITICAL,
        category=AlertCategory.SECURITY,
    ),
)

# 2) El operador (Z77) aprueba un correo externo (Human-in-the-Loop)
admin = CallerContext(
    caller_id="operator-z77",
    permission_level=PermissionLevel.LEVEL_4_ADMIN,
    operator_code="Z77",
)
approval_token = dispatcher.mint_hitl_approval(
    admin,
    recipient_email="cto@cliente.example",
    subject="Resumen tecnico de evaluacion Scyfa",
    ttl_seconds=900,
)

# 3) El agente multiagente despacha el correo a nombre de Project Lazarus con el token
agent_external = CallerContext(
    caller_id="scyfa-executive-agent",
    permission_level=PermissionLevel.LEVEL_3_AGENT_EXTERNAL_HITL,
    source_system="scyfa-multiagent",
)

dispatcher.send_on_behalf_of_lazzarus(
    agent_external,
    ExternalMessageRequest(
        to_email="cto@cliente.example",
        recipient_name="Direccion de Ingenieria",
        subject="Resumen tecnico de evaluacion Scyfa",
        body="Adjuntamos el alcance propuesto para el piloto tecnico de 2 semanas.",
        cc_z_codes=("Z77", "Z1"),
        hitl_approval_token=approval_token,
    ),
)
```

---

## Integración con `lazzarus_website` o Sistemas No-Python (Puente HTTP)

```bash
lazzarus-dispatch serve --host 127.0.0.1 --port 8770
```

Endpoints autenticados con `Authorization: Bearer <API_KEY>`:
- `GET /health`
- `POST /v1/website-contact` (`LEVEL_1_WEBSITE_INGRESS`+)
- `POST /v1/alerts` (`LEVEL_0`..`LEVEL_4` según urgencia)
- `POST /v1/external` (`LEVEL_3_AGENT_EXTERNAL_HITL` + `hitl_approval_token`, o `LEVEL_4_ADMIN`)
- `POST /v1/hitl/mint` (`LEVEL_4_ADMIN`)

---

## Pruebas

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

---

## Servidor SMTP Propio Entrante (`@tu-dominio`) en tu Computadora

`lazzarus-dispatch` incluye su propio servidor **SMTP entrante RFC-5321** en Python puro (`src/lazzarus_dispatch/inbound/`), con protección anti-open-relay, rate limiting por IP, soporte `STARTTLS` opcional, almacenamiento persistente por integrante (`maildata/<ZCODE>/*.eml`) y reenvío opcional de alertas urgentes.

### Buzones Oficiales Automáticos por Integrante

Al configurar `LAZZARUS_MAIL_DOMAIN=tu-dominio.dev`, el servidor acepta correo exclusivamente para los 8 integrantes y roles oficiales (y rechaza con `550` cualquier intento de open-relay o buzón inexistente):

- `z77@tu-dominio.dev` / `elias.ferro@tu-dominio.dev` (`Z77`)
- `z7@tu-dominio.dev` / `julian.soler@tu-dominio.dev` (`Z7`)
- `z6@tu-dominio.dev` / `lucio.fernandez@tu-dominio.dev` (`Z6`)
- `z1@tu-dominio.dev` / `iker.salas@tu-dominio.dev` (`Z1`)
- `z2@tu-dominio.dev` / `sebastian.quintero@tu-dominio.dev` (`Z2`)
- `z3@tu-dominio.dev` / `nico.arce@tu-dominio.dev` (`Z3`)
- `z4@tu-dominio.dev` / `dario.mendez@tu-dominio.dev` (`Z4`)
- `z5@tu-dominio.dev` / `mateo.varga@tu-dominio.dev` (`Z5`)
- Buzones compartidos: `contact@`, `scyfa@`, `studio@`, `security@`, `postmaster@`, `abuse@`

### Comandos para Encenderlo y Leer Bandejas

```bash
# Ver las direcciones activas para tu dominio
PYTHONPATH=src python3 -m lazzarus_dispatch.cli mailboxes --domain lazzarus.dev

# Levantar el servidor SMTP propio en tu PC (puerto 2525 sin root; estado fuera de git)
PYTHONPATH=src python3 -m lazzarus_dispatch.cli smtp-serve \
  --domain lazzarus.dev --host 0.0.0.0 --port 2525 --maildir ~/lazzarus-state/mail

# Con reenvio automatico de alertas a correos reales via Gmail SMTP:
PYTHONPATH=src python3 -m lazzarus_dispatch.cli smtp-serve \
  --domain lazzarus.dev --host 0.0.0.0 --port 2525 --maildir ~/lazzarus-state/mail --forward-alerts

# Leer los correos recibidos de cualquier integrante desde terminal:
PYTHONPATH=src python3 -m lazzarus_dispatch.cli inbox --code Z77 --maildir ~/lazzarus-state/mail
```

### Requisitos de Red para Recibir Correos Reales desde Internet en tu PC

1. **Registros DNS en tu dominio (Cloudflare / Porkbun):**
   - Registro `A`: `mail.tu-dominio.dev` -> tu IP pública (o IP del puente VPS) con **proxy desactivado (DNS Only / nube gris)** porque Cloudflare proxy no reenvía tráfico SMTP.
   - Registro `MX`: `@` -> `mail.tu-dominio.dev` (prioridad `10`).
2. **Puerto TCP 25 (dato técnico importante):**
   - Los servidores de correo del mundo (Gmail, Outlook, corporativos) siempre entregan correo entrante al **puerto TCP 25**.
   - Si tu router y proveedor de internet (ISP) permiten puerto 25 entrante, reenvía `25 -> 2525` en tu router hacia tu PC (así Python corre sin privilegios `root`).
   - Si tu ISP doméstico bloquea el puerto 25 o usa CGNAT (muy común en redes residenciales), levanta un puente mínimo gratuito (ej. una instancia **AWS EC2 `t2.micro` Free Tier**) y abre un túnel SSH reverso desde tu PC mientras esté encendida:
     ```bash
     ssh -N -R 0.0.0.0:2525:127.0.0.1:2525 usuario@TU_EC2_PUBLICA
     ```
     y en la EC2 redirige puerto `25 -> 2525` con `iptables`. Mientras tu PC esté encendida, todo correo enviado a `z77@tu-dominio.dev` (o cualquier integrante) llegará directo a tu máquina.

