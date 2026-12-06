#!/bin/bash
# Instala CARTERA//SERVIDOR como servicio en la Raspberry. Ejecutar desde ~/carteraCMD:
#   bash pi/instalar_pi.sh
set -e
cd "$(dirname "$0")/.."
sudo cp pi/cartera.service /etc/systemd/system/cartera.service
sudo systemctl daemon-reload
sudo systemctl enable --now cartera
sleep 3
bash pi/enlazar_pimonitor.sh || true
echo
echo "== CARTERA//SERVIDOR instalado =="
systemctl --no-pager --lines=0 status cartera | head -3
IP_LAN=$(hostname -I | awk '{print $1}')
IP_TS=$(tailscale ip -4 2>/dev/null | head -1 || true)
PUERTO=$(python3 -c "import json;print(json.load(open('$HOME/.cartera/servidor.json')).get('puerto',8805))")
CLAVE=$(python3 -c "import json;print(json.load(open('$HOME/.cartera/servidor.json'))['clave'])")
echo "En casa:        http://$IP_LAN:$PUERTO"
[ -n "$IP_TS" ] && echo "Con Tailscale:  http://$IP_TS:$PUERTO"
echo "Clave:          $CLAVE"
echo
echo "En el PC:  cartera conectar http://${IP_TS:-$IP_LAN}:$PUERTO $CLAVE"
