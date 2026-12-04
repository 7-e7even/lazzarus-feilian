# lazzarus-feilian — 飛廉 · ラザルス

```text
             風 伯   ·   飛 廉   ·   疾 風
         ╔═══════════════════════════════════╗
         ║      飛   廉    //    0 x 7 7     ║
         ║    急 報   ·   信 使   ·   密 印    ║
         ╚═══════════════════════════════════╝
          御 風 而 行  ·  疾 如 雷 電  ·  無 漏 無 失
```

> **Repositorio:** `7-e7even/lazzarus-feilian`  
> **Autor:** Hayao Yoshimura (`ハヤオ・ヨシムラ`) — `yoshimura.hayao@gmail.com`  
> **Rol en Project Lazarus (`lazZarus`):** Motor independiente de mensajería, enrutamiento de alertas por código `Z` y servidor SMTP propio. *(Separado de `lazzarus-website` y de `lazzarus-shibboleth`.)*

---

## I. Origen del Nombre: Feilian (`飛廉`), Espíritu del Viento

En la mitología china antigua —recogida en textos clásicos como el *Chu Ci* (`楚辭`, *Canciones de Chu*) y las crónicas tradicionales de la era Shang y Zhou—, **Feilian (`飛廉`, *Fēilián*)**, venerado también como **Fēngbó (`風伯`, *Señor del Viento*)**, es el espíritu que gobierna las corrientes del aire y recorre el cielo como mensajero de velocidad inalcanzable.

La iconografía tradicional lo describe como una criatura quimérica alada —cuerpo de ciervo, cabeza de ave, cuernos, cola de serpiente y pelaje moteado de leopardo— que resguarda los vientos en un odre sellado (`風囊`, *Fēngnáng*) para liberarlos solo con medida, dirección y propósito exactos.

### Correspondencia Arquitectónica en `lazzarus-feilian`

| Símbolo | Lectura | Principio en `lazzarus-feilian` |
|---|---|---|
| `飛廉` | *Fēilián* | Mensajero veloz del ecosistema Project Lazarus: despacho en milisegundos sin dependencias pesadas. |
| `風囊` | *Fēngnáng* (Odre del viento) | Contención y permisos **RBAC (`LEVEL_0` a `LEVEL_4`)**: ningún flujo saliente se libera sin autorización. |
| `急報` | *Jíbào* (Despacho urgente) | Jerarquía determinista de urgencias **`P0`–`P3`** dirigida a especialistas por código `Z` (`Z77`, `Z1`–`Z7`). |
| `密印` | *Mìyìn* (Sello secreto) | Aprobación criptográfica **Human-in-the-Loop (HMAC-SHA256)** ligada al destinatario y asunto exactos. |
| `信使` | *Xìnshǐ* (Emisario) | Envíos formales a nombre de `Project Lazarus`, puente HTTP autenticado y servidor SMTP entrante RFC-5321. |

> **Nota técnica:** El repositorio se llama **`lazzarus-feilian`**, y expone el paquete Python importable `lazzarus_dispatch` (y el binario CLI `lazzarus-dispatch`) para mantener compatibilidad directa con integraciones y pruebas.

---

## II. Niveles de Permisos — El Odre Sellado (`RBAC`)

| Nivel | Enum | Alcance Autorizado |
|---|---|---|
| `0` | `LEVEL_0_DRAFT_ONLY` | Solo genera borradores en memoria (`dry-run`); jamás transmite por SMTP. |
| `1` | `LEVEL_1_WEBSITE_INGRESS` | Reservado para `lazzarus-website` (`/api/contact`). Enruta consultas `P1`–`P3` al equipo interno; no puede emitir alertas `P0` ni correos externos arbitrarios. |
| `2` | `LEVEL_2_AGENT_INTERNAL` | Sistemas multiagente internos (ej. Scyfa). Pueden alertar a desarrolladores (`P0`–`P3`) según categoría y urgencia; bloqueados para correos externos. |
| `3` | `LEVEL_3_AGENT_EXTERNAL_HITL` | Sistemas multiagente autorizados a enviar correos **a nombre de `Project Lazarus`** a terceros **solo con un token HMAC `Human-in-the-Loop` válido y vigente**. |
| `4` | `LEVEL_4_ADMIN` | Operador administrador (`Z77`). Emite tokens HITL, envía correos externos directamente y despacha cualquier nivel de urgencia. |

---

## III. Matriz de Urgencia y Corrientes de Enrutamiento (`急報`)

- **`P0_CRITICAL`**: Escala de inmediato a `Z77` + `Z5` (Seguridad) + `Z1` (Operaciones) + especialistas de la categoría.
- **`P1_HIGH`**: Notifica a `Z77` + `Z1` + especialistas (ej. evaluación B2B de Scyfa -> `Z77`, `Z1`, `Z6`).
- **`P2_MEDIUM`**: Enruta por especialidad técnica (`ai_research` -> `Z7, Z77, Z6`; `platform_fullstack` -> `Z2, Z77`; `integrations` -> `Z4, Z77`; `security` -> `Z5, Z77, Z1`; `innovation` -> `Z3, Z77`).
- **`P3_LOW`**: Despacho de bajo ruido (`Z77` y especialista primario si aplica).

> **Regla OpSec (`無漏` — Cero Fugas):** Los correos reales de los integrantes nunca viven en el código fuente; se resuelven exclusivamente desde `LAZZARUS_DIRECTORY_JSON` o `LAZZARUS_EMAIL_<ZCODE>`.

---

## IV. Instalación (100 % Python 3.10+ Estándar, Cero Dependencias Externas)

**En local:**

```bash
cd ~/lazzarus/feilian
pip install -e .
```

**Desde otro proyecto Python (ej. orquestador multiagente de Scyfa):**

```bash
pip install git+ssh://git@github.com/7-e7even/lazzarus-feilian.git
```

---

## V. Uso como Librería Python (Multiagente + Alertas + HITL)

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

dispatcher = LazarusDispatcher.from_env()  # Usa Google/Gmail SMTP desde .env

# 1) Un agente interno dispara alerta P0 de seguridad hacia Z77, Z5 y Z1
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

# 2) El operador (Z77) emite el sello Human-in-the-Loop para un envio externo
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

# 3) El agente multiagente envia el correo a nombre de Project Lazarus con el token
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

## VI. Puente HTTP Autenticado (para `lazzarus-website` o Sistemas en C++/Go)

```bash
lazzarus-dispatch serve --host 127.0.0.1 --port 8770
```

Endpoints protegidos con `Authorization: Bearer <API_KEY>` (mapa en `LAZZARUS_CALLER_KEYS_JSON`):
- `GET /health`
- `POST /v1/website-contact` (`LEVEL_1_WEBSITE_INGRESS`+)
- `POST /v1/alerts` (`LEVEL_0`..`LEVEL_4` según urgencia)
- `POST /v1/external` (`LEVEL_3_AGENT_EXTERNAL_HITL` + `hitl_approval_token`, o `LEVEL_4_ADMIN`)
- `POST /v1/hitl/mint` (`LEVEL_4_ADMIN`)

---

## VII. Servidor SMTP Propio Entrante (`@tu-dominio`)

`lazzarus-feilian` incluye su propio servidor **SMTP entrante RFC-5321** en Python `asyncio` (`src/lazzarus_dispatch/inbound/`), con protección estricta anti-open-relay (`550`), rate limiting por IP, soporte `STARTTLS` opcional, almacenamiento atómico fuera de Git (`~/lazzarus-state/mail` en desarrollo; `/srv/lazzarus/mail` en nodos Linux) y reenvío opcional de alertas urgentes.

### Buzones Autorizados por Integrante (`Z77`, `Z1`–`Z7`)

Configurando `LAZZARUS_MAIL_DOMAIN=tu-dominio`:
- `z77@tu-dominio` / `elias.ferro@tu-dominio` (`Z77`)
- `z7@tu-dominio` / `julian.soler@tu-dominio` (`Z7`)
- `z6@tu-dominio` / `lucio.fernandez@tu-dominio` (`Z6`)
- `z1@tu-dominio` / `iker.salas@tu-dominio` (`Z1`)
- `z2@tu-dominio` / `sebastian.quintero@tu-dominio` (`Z2`)
- `z3@tu-dominio` / `nico.arce@tu-dominio` (`Z3`)
- `z4@tu-dominio` / `dario.mendez@tu-dominio` (`Z4`)
- `z5@tu-dominio` / `mateo.varga@tu-dominio` (`Z5`)
- Compartidos: `contact@`, `scyfa@`, `studio@`, `security@`, `postmaster@`, `abuse@`

### Comandos Operativos

```bash
# Listar direcciones activas para tu dominio
PYTHONPATH=src python3 -m lazzarus_dispatch.cli mailboxes --domain lazzrus.com

# Encender el servidor SMTP entrante (sin root; estado fuera de git)
PYTHONPATH=src python3 -m lazzarus_dispatch.cli smtp-serve \
  --domain lazzrus.com --host 0.0.0.0 --port 2525 --maildir ~/lazzarus-state/mail

# Con reenvio automatico de alertas urgentes via Gmail SMTP:
PYTHONPATH=src python3 -m lazzarus_dispatch.cli smtp-serve \
  --domain lazzrus.com --host 0.0.0.0 --port 2525 --maildir ~/lazzarus-state/mail --forward-alerts

# Consultar la bandeja local de cualquier integrante
PYTHONPATH=src python3 -m lazzarus_dispatch.cli inbox --code Z77 --maildir ~/lazzarus-state/mail
```

---

## VIII. Pruebas

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```
