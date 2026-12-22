#!/usr/bin/env bash
# Instala el temporizador nocturno (systemd de usuario). No toca el crontab.
set -euo pipefail
PROY="$HOME/Proyectos/demand_radar"
chmod +x "$PROY/scripts/run_nocturno.sh"
mkdir -p "$HOME/.config/systemd/user"

cat > "$HOME/.config/systemd/user/demand-radar-nocturno.service" <<UNIT
[Unit]
Description=demand_radar corrida nocturna (La Riviera, Trends, YouTube)

[Service]
Type=oneshot
ExecStart=$PROY/scripts/run_nocturno.sh
UNIT

cat > "$HOME/.config/systemd/user/demand-radar-nocturno.timer" <<UNIT
[Unit]
Description=demand_radar nocturno (recupera la corrida si el equipo estaba apagado)

[Timer]
OnCalendar=*-*-* 20:15:00
Persistent=true

[Install]
WantedBy=timers.target
UNIT

systemctl --user daemon-reload
systemctl --user enable --now demand-radar-nocturno.timer
# Permite que el temporizador actúe al arrancar, antes de iniciar sesión (puede pedir permisos)
loginctl enable-linger "$USER" || echo "Aviso: no se pudo activar 'linger'; el temporizador actuará al iniciar sesión."
systemctl --user list-timers | grep demand || true
echo
echo "Listo. Prueba manual: systemctl --user start demand-radar-nocturno.service"
echo "Después de comprobar que funciona, quita del crontab SOLO las líneas de trends, youtube, riviera y run_wholesalers."
