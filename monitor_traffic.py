# -*- coding: utf-8 -*-
"""
monitor_traffic.py -- Traffic Monitor (telemetria programavel) para o Ryu
==========================================================================

Baseado na aplicacao SimpleMonitor13 do Capitulo 3 ("Traffic Monitor") do
livro oficial do Ryu, com as seguintes extensoes:

  * Comutacao L2 herdada de ryu.app.simple_switch_13.SimpleSwitch13
    (OpenFlow 1.3). Opcionalmente as regras sao instaladas com granularidade
    L3/L4 (IP de origem/destino, protocolo e portas TCP/UDP), o que permite
    distinguir no monitor os fluxos ICMP, TCP e UDP gerados pelo iperf.
  * Thread cooperativa (hub.spawn) que consulta periodicamente os switches
    com OFPFlowStatsRequest e OFPPortStatsRequest em intervalo configuravel.
  * Calculo de vazao instantanea (kbit/s e Mbit/s) e taxa de pacotes (pkt/s)
    a partir da variacao dos contadores entre duas coletas.
  * Exportacao estruturada: CSV (uma linha por fluxo/porta por coleta) e
    API REST/JSON (Northbound) em http://<controlador>:8080/monitor/...
  * Medicao da sobrecarga da propria coleta no canal de controle
    (bytes das respostas de estatisticas por coleta, em controle.csv).

Configuracao por variaveis de ambiente (todas opcionais):

  MONITOR_INTERVAL      intervalo de coleta em segundos           (padrao: 10)
  MONITOR_OUTPUT_DIR    pasta onde os CSV sao gravados            (padrao: resultados)
  MONITOR_GRANULARITY   "l4" = regras por IP/protocolo/porta,
                        "l2" = regras por MAC, como no livro      (padrao: l4)
  FLOW_IDLE_TIMEOUT     idle_timeout (s) das regras aprendidas;
                        0 = regras permanentes                    (padrao: 30)

Execucao:

  ryu-manager monitor_traffic.py
  MONITOR_INTERVAL=2 ryu-manager monitor_traffic.py      # coleta a cada 2 s
"""

import csv
import json
import os
import time
from operator import attrgetter

from ryu.app import simple_switch_13
from ryu.app.wsgi import ControllerBase, WSGIApplication, route
from ryu.controller import ofp_event
from ryu.controller.handler import (DEAD_DISPATCHER, MAIN_DISPATCHER,
                                    set_ev_cls)
from ryu.lib import hub
from ryu.lib.packet import ether_types, ethernet, in_proto, ipv4, packet, tcp, udp
from webob import Response

# Nome usado para entregar a instancia da aplicacao ao controlador REST.
MONITOR_INSTANCE_NAME = 'traffic_monitor_app'

# Nomes legiveis para os protocolos IP mais comuns (campo ip_proto).
IP_PROTO_NAMES = {1: 'ICMP', 6: 'TCP', 17: 'UDP'}

# No OpenFlow 1.3, um contador com todos os bits em 1 significa "indisponivel".
# O OVS responde assim, por exemplo, quando a interface esta sendo removida.
COUNTER_UNAVAILABLE = 0xFFFFFFFFFFFFFFFF

# Cabecalhos dos arquivos CSV exportados.
FLOW_CSV_FIELDS = [
    'timestamp', 'elapsed_s', 'dpid', 'in_port', 'out_port',
    'eth_src', 'eth_dst', 'eth_type', 'ip_proto', 'ipv4_src', 'ipv4_dst',
    'l4_src', 'l4_dst', 'packet_count', 'byte_count', 'duration_s',
    'pkt_rate_pps', 'throughput_kbps',
]
PORT_CSV_FIELDS = [
    'timestamp', 'elapsed_s', 'dpid', 'port_no',
    'rx_packets', 'tx_packets', 'rx_bytes', 'tx_bytes',
    'rx_errors', 'tx_errors', 'rx_dropped', 'tx_dropped', 'duration_s',
    'rx_pps', 'tx_pps', 'rx_kbps', 'tx_kbps',
]
CTRL_CSV_FIELDS = [
    'timestamp', 'elapsed_s', 'dpid', 'tipo', 'entradas', 'mensagens',
    'bytes_reply',
]


def _env_int(name, default):
    """Le um inteiro de uma variavel de ambiente, com valor padrao."""
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


class TrafficMonitor13(simple_switch_13.SimpleSwitch13):
    """Switch de aprendizagem L2 (OpenFlow 1.3) com telemetria periodica.

    A heranca de SimpleSwitch13 fornece:
      * self.mac_to_port (tabela de aprendizagem MAC -> porta por switch);
      * switch_features_handler, que instala a regra table-miss
        (prioridade 0, envia ao controlador) quando o switch conecta.
    """

    # Contexto WSGI: o Ryu cria um servidor HTTP (porta 8080) para a API REST.
    _CONTEXTS = {'wsgi': WSGIApplication}

    def __init__(self, *args, **kwargs):
        super(TrafficMonitor13, self).__init__(*args, **kwargs)

        # ---- Configuracao -------------------------------------------------
        self.interval = max(1, _env_int('MONITOR_INTERVAL', 10))
        self.granularity = os.environ.get('MONITOR_GRANULARITY', 'l4').lower()
        self.idle_timeout = max(0, _env_int('FLOW_IDLE_TIMEOUT', 30))
        self.output_dir = os.environ.get('MONITOR_OUTPUT_DIR', 'resultados')

        # ---- Estado do monitor --------------------------------------------
        self.datapaths = {}       # dpid -> datapath dos switches conectados
        self.start_time = time.time()

        # Ultima leitura de cada contador, para calcular as taxas:
        #   chave -> (packets, bytes, duracao_em_segundos, instante_da_coleta)
        self.flow_prev = {}
        self.port_prev = {}

        # Partes de respostas multipart ainda incompletas (dpid -> lista).
        self._flow_parts = {}
        self._port_parts = {}

        # Ultimo snapshot consolidado, servido pela API REST em JSON.
        self.latest_flows = {}    # dpid -> lista de fluxos
        self.latest_ports = {}    # dpid -> {porta: estatisticas}

        # ---- Exportacao CSV -----------------------------------------------
        os.makedirs(self.output_dir, exist_ok=True)
        self.flow_csv = self._open_csv('flow_stats.csv', FLOW_CSV_FIELDS)
        self.port_csv = self._open_csv('port_stats.csv', PORT_CSV_FIELDS)
        self.ctrl_csv = self._open_csv('controle.csv', CTRL_CSV_FIELDS)

        # ---- API REST (Northbound) ----------------------------------------
        wsgi = kwargs['wsgi']
        wsgi.register(MonitorRestController,
                      {MONITOR_INSTANCE_NAME: self})

        # ---- Thread cooperativa de coleta ---------------------------------
        # hub.spawn cria uma green thread (eventlet): ela divide o mesmo
        # processo com o laco de eventos do Ryu e cede a CPU em hub.sleep().
        self.monitor_thread = hub.spawn(self._monitor)

        self.logger.info('TrafficMonitor13 iniciado: intervalo=%ds, '
                         'granularidade=%s, idle_timeout=%ds, saida=%s/',
                         self.interval, self.granularity, self.idle_timeout,
                         self.output_dir)

    # ======================================================================
    # Utilitarios de exportacao
    # ======================================================================
    def _open_csv(self, filename, fields):
        """Abre (em modo append) um CSV e escreve o cabecalho se for novo."""
        path = os.path.join(self.output_dir, filename)
        is_new = not os.path.exists(path) or os.path.getsize(path) == 0
        fh = open(path, 'a', newline='')
        writer = csv.DictWriter(fh, fieldnames=fields)
        if is_new:
            writer.writeheader()
            fh.flush()
        return fh, writer

    @staticmethod
    def _write_rows(csv_pair, rows):
        fh, writer = csv_pair
        writer.writerows(rows)
        fh.flush()

    # ======================================================================
    # Comutacao L2 (herdada e estendida)
    # ======================================================================
    def add_flow(self, datapath, priority, match, actions, buffer_id=None,
                 idle_timeout=0):
        """Instala uma regra (FlowMod) no switch.

        Mesma assinatura do SimpleSwitch13, com o parametro extra
        idle_timeout. A regra table-miss, instalada pela classe-mae, chega
        aqui com idle_timeout=0 (permanente).
        """
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser
        inst = [parser.OFPInstructionActions(ofproto.OFPIT_APPLY_ACTIONS,
                                             actions)]
        kwargs = dict(datapath=datapath, priority=priority, match=match,
                      instructions=inst, idle_timeout=idle_timeout)
        if buffer_id is not None and buffer_id != ofproto.OFP_NO_BUFFER:
            kwargs['buffer_id'] = buffer_id
        datapath.send_msg(parser.OFPFlowMod(**kwargs))

    def _build_match(self, parser, in_port, pkt, eth):
        """Monta o OFPMatch da regra aprendida.

        Modo "l2": in_port + eth_src + eth_dst (igual ao livro).
        Modo "l4": acrescenta eth_type e, para IPv4, os enderecos IP, o
        protocolo e as portas TCP/UDP. Cada regra passa a representar um
        fluxo de transporte, e os contadores (packet_count/byte_count) de
        ICMP, TCP e UDP ficam separados. Como todas as regras incluem
        eth_type, uma regra de ARP nunca "engole" o trafego IPv4 entre os
        mesmos hosts.
        """
        fields = dict(in_port=in_port, eth_src=eth.src, eth_dst=eth.dst)
        if self.granularity != 'l4':
            return parser.OFPMatch(**fields)

        fields['eth_type'] = eth.ethertype
        ip = pkt.get_protocol(ipv4.ipv4)
        if ip is not None:
            fields.update(ipv4_src=ip.src, ipv4_dst=ip.dst, ip_proto=ip.proto)
            # (fragmentos IP sem cabecalho L4 ficam so com a regra L3)
            seg = pkt.get_protocol(tcp.tcp)
            dgr = pkt.get_protocol(udp.udp)
            if ip.proto == in_proto.IPPROTO_TCP and seg is not None:
                fields.update(tcp_src=seg.src_port, tcp_dst=seg.dst_port)
            elif ip.proto == in_proto.IPPROTO_UDP and dgr is not None:
                fields.update(udp_src=dgr.src_port, udp_dst=dgr.dst_port)
        return parser.OFPMatch(**fields)

    @set_ev_cls(ofp_event.EventOFPPacketIn, MAIN_DISPATCHER)
    def _packet_in_handler(self, ev):
        """Aprende MAC -> porta e encaminha o pacote (sobrescreve o pai)."""
        msg = ev.msg
        datapath = msg.datapath
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser
        in_port = msg.match['in_port']

        pkt = packet.Packet(msg.data)
        eth = pkt.get_protocols(ethernet.ethernet)[0]
        if eth.ethertype == ether_types.ETH_TYPE_LLDP:
            return  # ignora LLDP

        dpid = datapath.id
        self.mac_to_port.setdefault(dpid, {})
        self.mac_to_port[dpid][eth.src] = in_port   # aprendizagem

        out_port = self.mac_to_port[dpid].get(eth.dst, ofproto.OFPP_FLOOD)
        actions = [parser.OFPActionOutput(out_port)]

        # Destino conhecido: instala regra para os proximos pacotes nao
        # passarem pelo controlador (prioridade 1, como no livro).
        if out_port != ofproto.OFPP_FLOOD:
            match = self._build_match(parser, in_port, pkt, eth)
            if msg.buffer_id != ofproto.OFP_NO_BUFFER:
                self.add_flow(datapath, 1, match, actions, msg.buffer_id,
                              idle_timeout=self.idle_timeout)
                return  # o switch encaminha o pacote bufferizado
            self.add_flow(datapath, 1, match, actions,
                          idle_timeout=self.idle_timeout)

        data = msg.data if msg.buffer_id == ofproto.OFP_NO_BUFFER else None
        out = parser.OFPPacketOut(datapath=datapath, buffer_id=msg.buffer_id,
                                  in_port=in_port, actions=actions, data=data)
        datapath.send_msg(out)

    # ======================================================================
    # Registro dos switches e laco de coleta
    # ======================================================================
    @set_ev_cls(ofp_event.EventOFPStateChange,
                [MAIN_DISPATCHER, DEAD_DISPATCHER])
    def _state_change_handler(self, ev):
        """Mantem a lista de switches ativos que serao consultados."""
        datapath = ev.datapath
        if ev.state == MAIN_DISPATCHER:
            if datapath.id not in self.datapaths:
                self.logger.info('switch conectado: dpid=%016x', datapath.id)
                self.datapaths[datapath.id] = datapath
        elif ev.state == DEAD_DISPATCHER:
            if datapath.id in self.datapaths:
                self.logger.info('switch desconectado: dpid=%016x',
                                 datapath.id)
                del self.datapaths[datapath.id]
                self.latest_flows.pop(datapath.id, None)
                self.latest_ports.pop(datapath.id, None)

    def _monitor(self):
        """Corrotina periodica: envia as requisicoes de estatisticas."""
        while True:
            # list(...) evita erro se um switch conectar/desconectar
            # enquanto o dicionario e percorrido.
            for dp in list(self.datapaths.values()):
                self._request_stats(dp)
            hub.sleep(self.interval)

    def _request_stats(self, datapath):
        """Envia OFPFlowStatsRequest e OFPPortStatsRequest ao switch."""
        ofproto = datapath.ofproto
        parser = datapath.ofproto_parser

        # Todas as regras de todas as tabelas.
        datapath.send_msg(parser.OFPFlowStatsRequest(datapath))
        # Todas as portas (OFPP_ANY).
        datapath.send_msg(parser.OFPPortStatsRequest(datapath, 0,
                                                     ofproto.OFPP_ANY))

    # ======================================================================
    # Calculo de taxas
    # ======================================================================
    @staticmethod
    def _rates(prev, packets, nbytes, duration, now):
        """Retorna (pkt/s, kbit/s) entre a leitura anterior e a atual.

        O intervalo usa preferencialmente a duracao informada pelo proprio
        switch (duration_sec + duration_nsec), que nao sofre com o atraso do
        canal de controle. Se ela nao avancar, usa o relogio do controlador.
        Na primeira leitura (ou se o contador zerou porque a regra foi
        recriada), a taxa e a media desde a criacao da regra/porta.
        """
        if prev is None or packets < prev[0] or nbytes < prev[1]:
            period = duration
            d_pkts, d_bytes = packets, nbytes
        else:
            period = duration - prev[2]
            if period <= 0:
                period = now - prev[3]
            d_pkts, d_bytes = packets - prev[0], nbytes - prev[1]
        if period <= 0:
            return 0.0, 0.0
        return d_pkts / period, (d_bytes * 8.0) / period / 1000.0

    # ======================================================================
    # Tratamento das respostas
    # ======================================================================
    def _collect_multipart(self, ev, buffers):
        """Junta respostas multipart divididas em varias mensagens.

        Com muitas regras/portas o switch pode fatiar a resposta e marcar
        as partes intermediarias com OFPMPF_REPLY_MORE. Retorna a lista
        completa quando chega a ultima parte, ou None enquanto faltar parte.
        """
        msg = ev.msg
        dpid = msg.datapath.id
        parts = buffers.setdefault(dpid, {'body': [], 'bytes': 0, 'msgs': 0})
        parts['body'].extend(msg.body)
        parts['bytes'] += getattr(msg, 'msg_len', 0) or 0
        parts['msgs'] += 1
        if msg.flags & msg.datapath.ofproto.OFPMPF_REPLY_MORE:
            return None
        done = buffers.pop(dpid)
        self._log_overhead(dpid, 'flow' if buffers is self._flow_parts
                           else 'port', done)
        return done['body']

    def _log_overhead(self, dpid, kind, parts):
        """Registra o custo da coleta no canal de controle (controle.csv).

        msg_len e o tamanho da mensagem OpenFlow recebida (cabecalho +
        corpo), sem contar TCP/IP. Permite medir como a sobrecarga cresce
        com o numero de regras e com a frequencia de coleta.
        """
        now = time.time()
        self._write_rows(self.ctrl_csv, [{
            'timestamp': round(now, 3),
            'elapsed_s': round(now - self.start_time, 3),
            'dpid': dpid, 'tipo': kind, 'entradas': len(parts['body']),
            'mensagens': parts['msgs'], 'bytes_reply': parts['bytes'],
        }])

    @set_ev_cls(ofp_event.EventOFPFlowStatsReply, MAIN_DISPATCHER)
    def _flow_stats_reply_handler(self, ev):
        """Decodifica OFPFlowStatsReply e calcula a vazao por fluxo."""
        body = self._collect_multipart(ev, self._flow_parts)
        if body is None:
            return
        dpid = ev.msg.datapath.id
        now = time.time()
        elapsed = now - self.start_time

        rows = []
        # Apenas as regras aprendidas (prioridade 1); ignora o table-miss.
        # Tambem descarta regras com contadores indisponiveis (2^64 - 1).
        flows = [f for f in body if f.priority == 1
                 and COUNTER_UNAVAILABLE not in (f.packet_count, f.byte_count)]
        for stat in sorted(flows, key=lambda f: (f.match.get('in_port', 0),
                                                 f.match.get('eth_dst', ''),
                                                 f.match.get('ipv4_dst', ''))):
            m = stat.match
            ip_proto = m.get('ip_proto')
            l4_src = m.get('tcp_src', m.get('udp_src'))
            l4_dst = m.get('tcp_dst', m.get('udp_dst'))

            # Porta de saida: primeira acao OUTPUT da primeira instrucao.
            out_port = None
            if stat.instructions and getattr(stat.instructions[0],
                                             'actions', None):
                out_port = stat.instructions[0].actions[0].port

            key = (dpid, m.get('in_port'), m.get('eth_src'), m.get('eth_dst'),
                   m.get('eth_type'), ip_proto, m.get('ipv4_src'),
                   m.get('ipv4_dst'), l4_src, l4_dst)
            duration = stat.duration_sec + stat.duration_nsec / 1e9
            pps, kbps = self._rates(self.flow_prev.get(key), stat.packet_count,
                                    stat.byte_count, duration, now)
            self.flow_prev[key] = (stat.packet_count, stat.byte_count,
                                   duration, now)

            rows.append({
                'timestamp': round(now, 3), 'elapsed_s': round(elapsed, 3),
                'dpid': dpid, 'in_port': m.get('in_port'),
                'out_port': out_port, 'eth_src': m.get('eth_src'),
                'eth_dst': m.get('eth_dst'), 'eth_type': m.get('eth_type'),
                'ip_proto': ip_proto, 'ipv4_src': m.get('ipv4_src'),
                'ipv4_dst': m.get('ipv4_dst'), 'l4_src': l4_src,
                'l4_dst': l4_dst, 'packet_count': stat.packet_count,
                'byte_count': stat.byte_count,
                'duration_s': round(duration, 3),
                'pkt_rate_pps': round(pps, 2),
                'throughput_kbps': round(kbps, 3),
            })

        # Descarta o estado de regras que expiraram (idle_timeout).
        alive = {(r['dpid'], r['in_port'], r['eth_src'], r['eth_dst'],
                  r['eth_type'], r['ip_proto'], r['ipv4_src'], r['ipv4_dst'],
                  r['l4_src'], r['l4_dst']) for r in rows}
        for k in [k for k in self.flow_prev if k[0] == dpid and k not in alive]:
            del self.flow_prev[k]

        self.latest_flows[dpid] = rows
        self._write_rows(self.flow_csv, rows)
        self._log_flows(dpid, rows)

    @set_ev_cls(ofp_event.EventOFPPortStatsReply, MAIN_DISPATCHER)
    def _port_stats_reply_handler(self, ev):
        """Decodifica OFPPortStatsReply e calcula a vazao rx/tx por porta."""
        body = self._collect_multipart(ev, self._port_parts)
        if body is None:
            return
        datapath = ev.msg.datapath
        dpid = datapath.id
        now = time.time()
        elapsed = now - self.start_time

        rows = []
        for stat in sorted(body, key=attrgetter('port_no')):
            if stat.port_no == datapath.ofproto.OFPP_LOCAL:
                continue  # porta interna do OVS, sem host conectado
            if COUNTER_UNAVAILABLE in (stat.rx_packets, stat.tx_packets,
                                       stat.rx_bytes, stat.tx_bytes):
                continue  # contadores indisponiveis (porta sendo removida)
            duration = stat.duration_sec + stat.duration_nsec / 1e9
            prev = self.port_prev.get((dpid, stat.port_no))  # (rx, tx)
            rx_pps, rx_kbps = self._rates(prev and prev[0], stat.rx_packets,
                                          stat.rx_bytes, duration, now)
            tx_pps, tx_kbps = self._rates(prev and prev[1], stat.tx_packets,
                                          stat.tx_bytes, duration, now)
            self.port_prev[(dpid, stat.port_no)] = (
                (stat.rx_packets, stat.rx_bytes, duration, now),
                (stat.tx_packets, stat.tx_bytes, duration, now))

            rows.append({
                'timestamp': round(now, 3), 'elapsed_s': round(elapsed, 3),
                'dpid': dpid, 'port_no': stat.port_no,
                'rx_packets': stat.rx_packets, 'tx_packets': stat.tx_packets,
                'rx_bytes': stat.rx_bytes, 'tx_bytes': stat.tx_bytes,
                'rx_errors': stat.rx_errors, 'tx_errors': stat.tx_errors,
                'rx_dropped': stat.rx_dropped, 'tx_dropped': stat.tx_dropped,
                'duration_s': round(duration, 3),
                'rx_pps': round(rx_pps, 2), 'tx_pps': round(tx_pps, 2),
                'rx_kbps': round(rx_kbps, 3), 'tx_kbps': round(tx_kbps, 3),
            })

        self.latest_ports[dpid] = {r['port_no']: r for r in rows}
        self._write_rows(self.port_csv, rows)
        self._log_ports(dpid, rows)

    # ======================================================================
    # Saida legivel no terminal
    # ======================================================================
    @staticmethod
    def _fmt_rate(kbps):
        """Formata uma vazao em kbit/s ou Mbit/s, o que for mais legivel."""
        if kbps >= 1000:
            return '%9.2f Mbit/s' % (kbps / 1000.0)
        return '%9.2f kbit/s' % kbps

    def _log_flows(self, dpid, rows):
        self.logger.info('')
        self.logger.info('[t=%6.1fs] FLUXOS  dpid=%016x',
                         time.time() - self.start_time, dpid)
        fmt = '%3s %-5s %-21s -> %-21s %4s %10s %12s %8s %16s'
        self.logger.info(fmt, 'in', 'proto', 'origem', 'destino', 'out',
                         'pacotes', 'bytes', 'pkt/s', 'vazao')
        self.logger.info(fmt, '---', '-----', '-' * 21, '-' * 21, '----',
                         '-' * 10, '-' * 12, '-' * 8, '-' * 16)
        for r in rows:
            if r['ipv4_src']:
                proto = IP_PROTO_NAMES.get(r['ip_proto'], str(r['ip_proto']))
                src = r['ipv4_src'] + (':%s' % r['l4_src']
                                       if r['l4_src'] is not None else '')
                dst = r['ipv4_dst'] + (':%s' % r['l4_dst']
                                       if r['l4_dst'] is not None else '')
            else:
                proto = 'ARP' if r['eth_type'] == 0x0806 else 'L2'
                src, dst = r['eth_src'], r['eth_dst']
            self.logger.info('%3s %-5s %-21s -> %-21s %4s %10d %12d %8.1f %s',
                             r['in_port'], proto, src, dst, r['out_port'],
                             r['packet_count'], r['byte_count'],
                             r['pkt_rate_pps'],
                             self._fmt_rate(r['throughput_kbps']))

    def _log_ports(self, dpid, rows):
        self.logger.info('')
        self.logger.info('[t=%6.1fs] PORTAS  dpid=%016x',
                         time.time() - self.start_time, dpid)
        fmt = '%5s  %10s %12s %6s  %10s %12s %6s  %16s %16s'
        self.logger.info(fmt, 'porta', 'rx-pkts', 'rx-bytes', 'rx-err',
                         'tx-pkts', 'tx-bytes', 'tx-err', 'rx-vazao',
                         'tx-vazao')
        self.logger.info(fmt, '-----', '-' * 10, '-' * 12, '------',
                         '-' * 10, '-' * 12, '------', '-' * 16, '-' * 16)
        for r in rows:
            self.logger.info('%5d  %10d %12d %6d  %10d %12d %6d  %s %s',
                             r['port_no'], r['rx_packets'], r['rx_bytes'],
                             r['rx_errors'], r['tx_packets'], r['tx_bytes'],
                             r['tx_errors'], self._fmt_rate(r['rx_kbps']),
                             self._fmt_rate(r['tx_kbps']))


class MonitorRestController(ControllerBase):
    """API REST (Northbound) que expoe o ultimo snapshot em JSON.

    GET /monitor/ports   -> estatisticas e vazao por porta de cada switch
    GET /monitor/flows   -> estatisticas e vazao por fluxo de cada switch
    GET /monitor/config  -> parametros atuais do monitor
    """

    def __init__(self, req, link, data, **config):
        super(MonitorRestController, self).__init__(req, link, data, **config)
        self.app = data[MONITOR_INSTANCE_NAME]

    @staticmethod
    def _json(obj):
        return Response(content_type='application/json',
                        body=json.dumps(obj, indent=2).encode('utf-8'))

    @route('monitor', '/monitor/ports', methods=['GET'])
    def get_ports(self, req, **kwargs):
        return self._json({'%016x' % dpid: ports
                           for dpid, ports in self.app.latest_ports.items()})

    @route('monitor', '/monitor/flows', methods=['GET'])
    def get_flows(self, req, **kwargs):
        return self._json({'%016x' % dpid: flows
                           for dpid, flows in self.app.latest_flows.items()})

    @route('monitor', '/monitor/config', methods=['GET'])
    def get_config(self, req, **kwargs):
        return self._json({'interval_s': self.app.interval,
                           'granularity': self.app.granularity,
                           'idle_timeout_s': self.app.idle_timeout,
                           'switches': ['%016x' % d
                                        for d in self.app.datapaths]})
