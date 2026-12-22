#!/usr/bin/env bash
# Corrida nocturna en secuencia. Cada fuente corre en sus días; si el equipo estaba apagado,
# se recupera al volver a encender (si pasaron más de 4,5 días desde la última vez).
# Un fallo en un paso no detiene los siguientes.
cd "$HOME/Proyectos/demand_radar" || exit 1
mkdir -p logs
if [ -f .env ]; then set -a; source .env; set +a; fi

# ---- Ajustes (días ISO: lunes=1 ... domingo=7) ----
INCLUIR_TIENDAS=0        # pasar a 1 cuando una petición de prueba a las tiendas dé 200
DIAS_TIENDAS="1 4"       # tiendas Shopify: lunes y jueves
DIAS_RIVIERA="1 4"       # La Riviera: lunes y jueves
# Trends y YouTube corren todos los días
LOG=logs/nocturno.log

# Si el equipo acaba de encender, espera a tener red (máximo ~5 minutos)
for _ in $(seq 1 30); do getent hosts www.google.com >/dev/null 2>&1 && break; sleep 10; done

paso()  { echo "=== $1: $(date -Iseconds) ===" >> "$LOG"; }
falla() { echo "!!! FALLÓ $1 (código $2): $(date -Iseconds)" >> "$LOG"; }
# toca "<días>" <nombre>: verdadero si hoy es uno de esos días y aún no corrió hoy,
# o si está atrasada (más de 4,5 días desde la última vez)
toca() {
  local marca="logs/.ultima_$2" hoy="${HOY_ISO:-$(date +%u)}"
  [ ! -f "$marca" ] && return 0
  [ "$(date -r "$marca" +%F)" = "$(date +%F)" ] && return 1
  case " $1 " in *" $hoy "*) return 0 ;; esac
  [ -n "$(find "$marca" -mmin +6480 2>/dev/null)" ]
}

if [ "$INCLUIR_TIENDAS" = "1" ] && toca "$DIAS_TIENDAS" tiendas; then
  paso tiendas
  scripts/run_wholesalers.sh >> "$LOG" 2>&1 || falla tiendas $?
  touch logs/.ultima_tiendas
fi

if toca "$DIAS_RIVIERA" riviera; then
  paso riviera
  .venv/bin/python -m ingestion.riviera_scraper --persistir >> logs/riviera.log 2>&1 || falla riviera $?
  touch logs/.ultima_riviera
fi

paso trends
.venv/bin/python -m ingestion.trends_fetcher >> logs/trends.log 2>&1 || falla trends $?

paso youtube
.venv/bin/python -m ingestion.youtube_fetcher >> logs/youtube.log 2>&1 || falla youtube $?

echo "=== fin: $(date -Iseconds) ===" >> "$LOG"
