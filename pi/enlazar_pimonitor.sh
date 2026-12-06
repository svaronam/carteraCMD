#!/bin/bash
# Añade el servicio "cartera" a Pi Monitor (pestaña Bots de esta Pi) usando la API de pi-agent.
#   bash ~/carteraCMD/pi/enlazar_pimonitor.sh
CONF=/etc/pi-agent/config.json
if [ ! -f "$CONF" ]; then
  echo "pi-agent no está instalado en esta Pi: nada que enlazar."
  exit 0
fi
TOKEN=$(sudo python3 -c "import json;print(json.load(open('$CONF'))['token'])")
PUERTO=$(sudo python3 -c "import json;print(json.load(open('$CONF')).get('port',8790))")
R=$(curl -s -X POST "http://127.0.0.1:$PUERTO/api/bots/link" \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"unit":"cartera.service","name":"cartera","cat":"otros"}')
case "$R" in
  *'"ok"'*) echo "Pi Monitor: cartera enlazada. Ya sale en la pestaña Bots de esta Pi." ;;
  *"ya está"*) echo "Pi Monitor: cartera ya estaba enlazada." ;;
  *) echo "Pi Monitor: no se pudo enlazar ($R)" ;;
esac
