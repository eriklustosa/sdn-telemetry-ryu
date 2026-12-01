#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
experimento.py -- roteiro automatizado de trafego no Mininet
=============================================================

Cria a mesma topologia do comando do enunciado

    sudo mn --topo single,3 --controller remote,ip=127.0.0.1,port=6653 \
            --switch ovsk,protocols=OpenFlow13

e executa um roteiro com fases bem definidas, para que os graficos mostrem
claramente cada tipo de trafego e a disputa pelo enlace de saida para h2:

    fase        inicio  fim   trafego
    ---------   ------  ----  ------------------------------------------
    baseline       0     10   nenhum (apenas aprendizagem inicial)
    icmp          10     30   h1 ping h2 (1 pacote/s, trafego leve)
    tcp           30     60   h1 -> h2  iperf TCP, 30 s
    udp           45     75   h3 -> h2  iperf UDP 10 Mbit/s, 30 s
                              (de 45 a 60 s TCP e UDP disputam s1-eth2)
    cooldown      75     85   nenhum

O controlador Ryu (monitor_traffic.py) deve estar rodando ANTES.

Uso:
    sudo python3 experimento.py               # enlaces de 100 Mbit/s
    sudo python3 experimento.py --bw 0        # sem limite (igual ao "mn" puro)
    sudo python3 experimento.py --cli         # abre a CLI do Mininet no fim

Saidas (pasta resultados/):
    eventos.csv            inicio/fim de cada fase (timestamp UNIX)
    iperf_tcp_h1.txt       relatorio do cliente TCP
    iperf_udp_h3.txt       relatorio do cliente UDP
    iperf_udp_server.txt   relatorio do servidor UDP (perda, jitter)
    ping_h1.txt            saida do ping
"""

import argparse
import csv
import os
import time
from functools import partial

from mininet.cli import CLI
from mininet.link import Link, TCLink
from mininet.log import info, setLogLevel
from mininet.net import Mininet
from mininet.node import OVSSwitch, RemoteController
from mininet.topo import SingleSwitchTopo

OUT = 'resultados'


class Roteiro:
    """Registra o inicio/fim de cada fase em resultados/eventos.csv."""

    def __init__(self, path):
        self.fh = open(path, 'w', newline='')
        self.writer = csv.writer(self.fh)
        self.writer.writerow(['timestamp', 'evento', 'fase'])
        self.t0 = time.time()
        self.marca('inicio', 'experimento')

    def marca(self, evento, fase):
        now = time.time()
        self.writer.writerow([round(now, 3), evento, fase])
        self.fh.flush()
        info('*** [t=%5.1fs] %s %s\n' % (now - self.t0, evento, fase))

    def espera_ate(self, t_rel):
        """Dorme ate o instante t_rel (segundos desde o inicio)."""
        restante = self.t0 + t_rel - time.time()
        if restante > 0:
            time.sleep(restante)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument('--bw', type=float, default=100,
                    help='banda de cada enlace em Mbit/s (0 = sem limite)')
    ap.add_argument('--ip', default='127.0.0.1', help='IP do controlador')
    ap.add_argument('--port', type=int, default=6653,
                    help='porta OpenFlow do controlador')
    ap.add_argument('--udp-bw', default='10M',
                    help='taxa do fluxo UDP do iperf (ex.: 10M, 50M)')
    ap.add_argument('--datapath', choices=('kernel', 'user'),
                    default=os.environ.get('MININET_DATAPATH', 'kernel'),
                    help='datapath do OVS: kernel (Linux nativo) ou user '
                         '(Docker Desktop, sem modulo openvswitch)')
    ap.add_argument('--cli', action='store_true',
                    help='abre a CLI do Mininet ao final')
    args = ap.parse_args()

    setLogLevel('info')
    os.makedirs(OUT, exist_ok=True)

    # Topologia single,3: um switch (s1) e tres hosts (h1, h2, h3).
    # Com --bw > 0 os enlaces sao limitados via TCLink (tc/HTB), o que torna
    # a saturacao visivel; com --bw 0 o comportamento e o do "mn" padrao.
    lopts = {'bw': args.bw} if args.bw > 0 else {}
    topo = SingleSwitchTopo(k=3, lopts=lopts)
    net = Mininet(topo=topo,
                  switch=partial(OVSSwitch, protocols='OpenFlow13',
                                 datapath=args.datapath),
                  link=TCLink if lopts else Link,
                  controller=None, autoSetMacs=True)
    net.addController('c0', controller=RemoteController,
                      ip=args.ip, port=args.port)
    net.start()

    h1, h2, h3 = net.get('h1', 'h2', 'h3')

    # No datapath userspace o OVS nao completa o checksum que o veth deixa
    # para o "hardware" calcular; sem isto o TCP nao funciona.
    if args.datapath == 'user':
        for h in (h1, h2, h3):
            h.cmd('ethtool -K %s tx off' % h.defaultIntf())

    rot = Roteiro(os.path.join(OUT, 'eventos.csv'))

    try:
        # Aprendizagem inicial (ARP + primeiras regras) antes da baseline.
        net.pingAll(timeout='1')

        # Servidores iperf em h2 (TCP na 5001 e UDP na 5001/udp).
        h2.cmd('iperf -s > /dev/null 2>&1 &')
        h2.cmd('iperf -s -u -i 2 > %s/iperf_udp_server.txt 2>&1 &' % OUT)

        rot.marca('inicio', 'baseline')
        rot.espera_ate(10)
        rot.marca('fim', 'baseline')

        # ICMP leve: 20 pings, 1 por segundo.
        rot.marca('inicio', 'icmp')
        h1.cmd('ping -c 20 %s > %s/ping_h1.txt 2>&1 &' % (h2.IP(), OUT))
        rot.espera_ate(30)
        rot.marca('fim', 'icmp')

        # TCP de alta vazao h1 -> h2 por 30 s.
        rot.marca('inicio', 'tcp')
        h1.cmd('iperf -c %s -t 30 -i 2 > %s/iperf_tcp_h1.txt 2>&1 &'
               % (h2.IP(), OUT))
        rot.espera_ate(45)

        # UDP h3 -> h2 por 30 s, sobreposto ao TCP durante 15 s.
        rot.marca('inicio', 'udp')
        h3.cmd('iperf -c %s -u -b %s -t 30 -i 2 > %s/iperf_udp_h3.txt 2>&1 &'
               % (h2.IP(), args.udp_bw, OUT))
        rot.espera_ate(61)
        rot.marca('fim', 'tcp')
        rot.espera_ate(76)
        rot.marca('fim', 'udp')

        rot.marca('inicio', 'cooldown')
        rot.espera_ate(86)
        rot.marca('fim', 'cooldown')
        rot.marca('fim', 'experimento')

        if args.cli:
            CLI(net)
    finally:
        # Os hosts do Mininet compartilham a tabela de processos do sistema,
        # entao um unico pkill encerra os iperf de todos eles.
        h1.cmd('pkill -f iperf 2>/dev/null')
        net.stop()


if __name__ == '__main__':
    main()
