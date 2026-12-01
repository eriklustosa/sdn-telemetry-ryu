#!/bin/bash
# Sobe o Open vSwitch dentro do container e detecta qual datapath usar.
#
#  kernel : o host tem o modulo "openvswitch" (Linux nativo). Desempenho melhor.
#  user   : sem o modulo (Docker Desktop no Windows/Mac). O OVS encaminha os
#           pacotes em espaco de usuario (datapath=netdev). Funciona igual para
#           o controlador; so a vazao maxima e menor.
set -e

if [ -d /sys/module/openvswitch ] || modprobe openvswitch 2>/dev/null; then
    export MININET_DATAPATH=kernel
else
    export MININET_DATAPATH=user
fi
echo "export MININET_DATAPATH=$MININET_DATAPATH" > /etc/profile.d/mininet_datapath.sh
grep -q mininet_datapath /root/.bashrc 2>/dev/null \
    || echo '. /etc/profile.d/mininet_datapath.sh' >> /root/.bashrc

# Inicia ovsdb-server e ovs-vswitchd "na mao" (o script de servico do Ubuntu
# aborta quando nao consegue carregar o modulo do kernel).
if ! pgrep -x ovs-vswitchd >/dev/null; then
    mkdir -p /var/run/openvswitch /var/log/openvswitch /etc/openvswitch
    [ -f /etc/openvswitch/conf.db ] || \
        ovsdb-tool create /etc/openvswitch/conf.db \
            /usr/share/openvswitch/vswitch.ovsschema
    ovsdb-server --remote=punix:/var/run/openvswitch/db.sock \
        --remote=db:Open_vSwitch,Open_vSwitch,manager_options \
        --pidfile --detach --log-file
    ovs-vsctl --no-wait init
    ovs-vswitchd --pidfile --detach --log-file
fi

echo "================================================================"
echo " Open vSwitch $(ovs-vsctl --version | head -1 | awk '{print $NF}') ativo | datapath: $MININET_DATAPATH"
if [ "$MININET_DATAPATH" = user ]; then
    echo " Modo userspace: use 'datapath=user' no --switch do mn e rode"
    echo "   mininet> source docker/offload_off.mn"
    echo " antes do iperf (veja docker/README_DOCKER.md)."
fi
echo "================================================================"

exec "$@"
