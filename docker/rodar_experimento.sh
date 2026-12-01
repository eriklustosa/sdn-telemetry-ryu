#!/bin/bash
# Roda o experimento completo dentro do container, em um unico comando:
#   1) inicia o Ryu (monitor_traffic.py) em segundo plano
#   2) executa o roteiro do Mininet (experimento.py)
#   3) encerra o Ryu e gera os graficos
#
# Uso (dentro do container, na pasta /projeto):
#   bash docker/rodar_experimento.sh            # coleta a cada 2 s, enlaces de 100 Mbit/s
#   INTERVALO=10 BW=0 bash docker/rodar_experimento.sh
set -e
cd /projeto
. /etc/profile.d/mininet_datapath.sh 2>/dev/null || true

INTERVALO=${INTERVALO:-2}
BW=${BW:-100}

mn -c >/dev/null 2>&1 || true
rm -rf resultados && mkdir -p resultados

echo "*** Iniciando Ryu (intervalo=${INTERVALO}s) -> resultados/ryu.log"
MONITOR_INTERVAL=$INTERVALO ryu-manager monitor_traffic.py > resultados/ryu.log 2>&1 &
RYU_PID=$!
trap 'kill $RYU_PID 2>/dev/null || true; mn -c >/dev/null 2>&1 || true' EXIT

# espera o Ryu abrir a porta OpenFlow
for _ in $(seq 1 30); do
    (echo > /dev/tcp/127.0.0.1/6653) 2>/dev/null && break
    sleep 1
done

echo "*** Executando experimento (datapath=${MININET_DATAPATH:-kernel}, bw=${BW})"
python3 experimento.py --bw "$BW" --datapath "${MININET_DATAPATH:-kernel}"

# uma ultima coleta para fechar a serie
sleep $((INTERVALO + 1))
kill $RYU_PID 2>/dev/null || true
wait $RYU_PID 2>/dev/null || true

echo "*** Gerando graficos"
python3 plot_resultados.py

echo
echo "*** Pronto. Arquivos em resultados/ (CSV, logs do iperf, ryu.log, graficos/)"
