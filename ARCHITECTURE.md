# lazzarus-dispatch — ラザルス · Arquitectura Modular

> **Autor:** Hayao Yoshimura (`ハヤオ・ヨシムラ`)

Guía para humanos y agentes de IA sobre cómo extender `lazzarus-dispatch` sin convertirlo en un monolito.

## Separación de Responsabilidades

- `models.py`: Enums (`Urgency`, `AlertCategory`, `PermissionLevel`, `MessageMode`) y dataclasses inmutables. Sin lógica de red ni I/O.
- `directory.py`: Resuelve códigos `Z` a correos exclusivamente desde variables de entorno. Cero correos hardcodeados.
- `router.py`: Reglas puras y deterministas de enrutamiento por urgencia (`P0`–`P3`) y dominio.
- `permissions.py`: Motor RBAC (`PermissionPolicy`) y gestor criptográfico HMAC-SHA256 para tokens `Human-in-the-Loop` (`HitlTokenManager`).
- `templates.py`: Renderizado seguro (HTML escapado + texto plano) para alertas internas y mensajes externos a nombre de `Project Lazarus`.
- `transports/`: Protocolo `EmailTransport` intercambiable (`gmail_smtp.py`, `dry_run.py`; extensible a `aws_ses.py`, `telegram.py`, `webhook.py`).
- `dispatcher.py`: Fachada principal (`LazarusDispatcher`) que compone política -> enrutamiento -> directorio -> plantilla -> transporte.
- `server.py` y `cli.py`: Adaptadores de entrada opcionales (puente HTTP y CLI) desacoplados del núcleo.
- `inbound/`: Subsistema independiente de servidor SMTP entrante RFC-5321 (`mailboxes.py`, `storage.py`, `smtp_server.py`) con whitelist anti-open-relay, almacenamiento local `.eml` + `index.jsonl` por código `Z` y puente opcional hacia `LazarusDispatcher`.

## Cómo Extender sin Acoplar

1. **Nuevo canal de salida (ej. AWS SES, Slack, Telegram):** Crea `src/lazzarus_dispatch/transports/<canal>.py` implementando el protocolo `EmailTransport` (o un `CompositeTransport` que envíe en paralelo).
2. **Nueva regla de clasificación con IA:** Implementa un clasificador separado que devuelva `(Urgency, AlertCategory)` antes de invocar `LazarusDispatcher.send_dev_alert()`, manteniendo `UrgencyRouter` como red de seguridad determinista.
3. **Nuevos consumidores (Scyfa, website, agentes autónomos):** Asigna siempre el nivel de permiso mínimo necesario (`Principle of Least Privilege`). Ningún agente debe recibir `LEVEL_4_ADMIN`.
