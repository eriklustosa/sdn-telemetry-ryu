#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
plot_resultados.py -- gera os graficos do artigo a partir dos CSV do monitor
=============================================================================

Le resultados/port_stats.csv, resultados/flow_stats.csv e (se existir)
resultados/eventos.csv, e gera em resultados/graficos/ (PNG 300 dpi + PDF):

  fig1_vazao_portas      vazao por porta do switch (rx h1, rx h3, tx para h2)
  fig2_vazao_fluxos      vazao por fluxo agregado por protocolo (ICMP/TCP/UDP)
  fig3_pacotes_fluxos    taxa de pacotes por protocolo (pkt/s, escala log)
  fig4_pacotes_portas    pacotes acumulados por porta (contadores OpenFlow)

e uma tabela resumo_fases.csv com a media de cada metrica em cada fase.

Uso:
    python3 plot_resultados.py                    # pasta padrao: resultados/
    python3 plot_resultados.py --dir outra_pasta --servidor 10.0.0.2

Dependencias: pandas, matplotlib.
"""

import argparse
import os

import matplotlib

matplotlib.use('Agg')  # gera arquivos sem precisar de interface grafica
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

# Paleta categorica (3 primeiras posicoes validadas para daltonismo).
CORES = ['#257de0', '#f47230', '#00b894']
TINTA = '#191919'
TINTA_2 = '#666666'
GRADE = '#e7e7e7'
EIXO = '#c2c2c2'

PROTO = {1: 'ICMP', 6: 'TCP', 17: 'UDP'}

plt.rcParams.update({
    'font.size': 9, 'axes.titlesize': 10, 'axes.labelsize': 9,
    'legend.fontsize': 8, 'xtick.labelsize': 8, 'ytick.labelsize': 8,
    'axes.edgecolor': EIXO, 'axes.labelcolor': TINTA_2,
    'xtick.color': TINTA_2, 'ytick.color': TINTA_2, 'text.color': TINTA,
    'axes.spines.top': False, 'axes.spines.right': False,
    'axes.grid': True, 'grid.color': GRADE, 'grid.linewidth': 0.6,
    'axes.axisbelow': True, 'legend.frameon': False,
    'savefig.dpi': 300, 'savefig.bbox': 'tight',
})


def carregar(pasta):
    portas = pd.read_csv(os.path.join(pasta, 'port_stats.csv'))
    fluxos = pd.read_csv(os.path.join(pasta, 'flow_stats.csv'))
    ev_path = os.path.join(pasta, 'eventos.csv')
    eventos = pd.read_csv(ev_path) if os.path.exists(ev_path) else None

    # Instante zero: inicio do experimento (se houver) ou primeira coleta.
    if eventos is not None and len(eventos):
        t0 = eventos['timestamp'].min()
        eventos['t'] = eventos['timestamp'] - t0
    else:
        t0 = min(portas['timestamp'].min(), fluxos['timestamp'].min())
    portas['t'] = portas['timestamp'] - t0
    fluxos['t'] = fluxos['timestamp'] - t0

    # Recorta a janela do experimento (descarta coletas antes/depois).
    if eventos is not None and len(eventos):
        fim = eventos['t'].max()
        portas = portas[(portas['t'] >= -1) & (portas['t'] <= fim + 1)]
        fluxos = fluxos[(fluxos['t'] >= -1) & (fluxos['t'] <= fim + 1)]
    return portas, fluxos, eventos


def fases(eventos):
    """Converte eventos.csv em lista de (nome, inicio, fim)."""
    if eventos is None:
        return []
    out = []
    for nome, g in eventos[eventos['fase'] != 'experimento'].groupby('fase'):
        ini = g.loc[g['evento'] == 'inicio', 't']
        fim = g.loc[g['evento'] == 'fim', 't']
        if len(ini) and len(fim):
            out.append((nome, float(ini.iloc[0]), float(fim.iloc[0])))
    return sorted(out, key=lambda f: f[1])


def sombrear_fases(ax, lista_fases):
    """Destaca as janelas de trafego ativo e escreve o nome de cada fase.

    O sombreado e semitransparente: onde TCP e UDP se sobrepoem (disputa
    pelo enlace) o fundo fica mais escuro.
    """
    for nome, ini, fim in lista_fases:
        if nome in ('tcp', 'udp', 'icmp'):
            ax.axvspan(ini, fim, color='#d9d9d9', alpha=0.45, zorder=0, lw=0)
        ax.text((ini + fim) / 2, 1.0, nome.upper(), transform=ax.get_xaxis_transform(),
                ha='center', va='bottom', fontsize=7, color=TINTA_2)
    if lista_fases:
        ax.set_xlim(min(f[1] for f in lista_fases) - 1,
                    max(f[2] for f in lista_fases) + 1)


def legenda(ax):
    """Legenda abaixo do eixo x, para nunca cobrir os dados."""
    ax.legend(loc='upper center', bbox_to_anchor=(0.5, -0.22), ncol=3)


def eixo_log(ax):
    """Escala log com rotulos decimais (0,001 / 0,1 / 10) em vez de 10^n."""
    ax.set_yscale('log')
    ax.yaxis.set_major_formatter(
        FuncFormatter(lambda v, _: ('%g' % v).replace('.', ',')))


def salvar(fig, pasta, nome):
    os.makedirs(pasta, exist_ok=True)
    for ext in ('png', 'pdf'):
        fig.savefig(os.path.join(pasta, '%s.%s' % (nome, ext)))
    plt.close(fig)
    print('  grafico: %s/%s.{png,pdf}' % (pasta, nome))


def nova_figura(titulo, ylabel):
    fig, ax = plt.subplots(figsize=(6.5, 2.8))
    ax.set_title(titulo, loc='left', pad=14, color=TINTA)
    ax.set_xlabel('tempo (s)')
    ax.set_ylabel(ylabel)
    return fig, ax


def linha(ax, x, y, i, rotulo, largura=1.6):
    ax.plot(x, y, color=CORES[i], lw=largura, marker='o', ms=3.5,
            markeredgecolor='white', markeredgewidth=0.6, label=rotulo)


def series_portas(portas, dpid):
    """Seleciona as 3 series que contam a historia da saturacao.

    A porta 2 tx (agregado entregue a h2) vem primeiro e e desenhada mais
    grossa, por baixo: quando so h1 transmite ela coincide com a porta 1 rx,
    e assim as duas linhas continuam visiveis.
    """
    p = portas[portas['dpid'] == dpid]
    return [
        ('porta 2 tx (s1 → h2)', p[p['port_no'] == 2], 'tx', 2, 3.4),
        ('porta 1 rx (h1 → s1)', p[p['port_no'] == 1], 'rx', 0, 1.6),
        ('porta 3 rx (h3 → s1)', p[p['port_no'] == 3], 'rx', 1, 1.6),
    ]


def fluxos_por_protocolo(fluxos, servidor):
    """Soma, a cada coleta, os fluxos no sentido cliente -> servidor."""
    f = fluxos.dropna(subset=['ip_proto'])
    f = f[f['ipv4_dst'] == servidor].copy()
    if f.empty:
        return None
    f['proto'] = f['ip_proto'].astype(int).map(PROTO).fillna('outro')
    agg = (f.groupby(['proto', 't'], as_index=False)
             .agg(throughput_kbps=('throughput_kbps', 'sum'),
                  pkt_rate_pps=('pkt_rate_pps', 'sum')))
    return agg


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', default='resultados')
    ap.add_argument('--servidor', default='10.0.0.2',
                    help='IP do servidor iperf (destino dos fluxos)')
    ap.add_argument('--dpid', type=int, default=None,
                    help='switch a plotar (padrao: o primeiro)')
    args = ap.parse_args()

    portas, fluxos, eventos = carregar(args.dir)
    saida = os.path.join(args.dir, 'graficos')
    lista_fases = fases(eventos)
    dpid = args.dpid if args.dpid is not None else int(portas['dpid'].iloc[0])

    # ---- Fig. 1: vazao por porta ---------------------------------------
    fig, ax = nova_figura('Vazão por porta do switch s1', 'vazão (Mbit/s)')
    sombrear_fases(ax, lista_fases)
    for rotulo, s, d, cor, lw in series_portas(portas, dpid):
        linha(ax, s['t'], s['%s_kbps' % d] / 1000.0, cor, rotulo, lw)
    ax.set_ylim(bottom=0)
    legenda(ax)
    salvar(fig, saida, 'fig1_vazao_portas')

    # ---- Fig. 2 e 3: fluxos por protocolo -------------------------------
    agg = fluxos_por_protocolo(fluxos, args.servidor)
    if agg is None:
        print('  aviso: sem fluxos IPv4 para %s (granularidade l2?); '
              'figs. 2 e 3 nao geradas' % args.servidor)
    else:
        # Cor segue a origem do trafego nas figuras de porta: TCP sai de h1
        # (porta 1, azul), UDP sai de h3 (porta 3, laranja).
        cor_proto = {'TCP': 0, 'UDP': 1, 'ICMP': 2}
        ordem = [p for p in ('TCP', 'UDP', 'ICMP') if p in set(agg['proto'])]
        for nome, col, escala, titulo, ylabel in (
                ('fig2_vazao_fluxos', 'throughput_kbps', 1000.0,
                 'Vazão por fluxo (sentido → %s), por protocolo' % args.servidor,
                 'vazão (Mbit/s, log)'),
                ('fig3_pacotes_fluxos', 'pkt_rate_pps', 1.0,
                 'Taxa de pacotes por fluxo (sentido → %s)' % args.servidor,
                 'pacotes/s (log)')):
            fig, ax = nova_figura(titulo, ylabel)
            sombrear_fases(ax, lista_fases)
            for proto in ordem:
                s = agg[(agg['proto'] == proto) & (agg[col] > 0)]
                linha(ax, s['t'], s[col] / escala, cor_proto[proto], proto)
            eixo_log(ax)
            legenda(ax)
            salvar(fig, saida, nome)

    # ---- Fig. 4: pacotes acumulados por porta ---------------------------
    fig, ax = nova_figura('Pacotes acumulados por porta (contadores OpenFlow)',
                          'pacotes (milhares)')
    sombrear_fases(ax, lista_fases)
    for rotulo, s, d, cor, lw in series_portas(portas, dpid):
        linha(ax, s['t'], s['%s_packets' % d] / 1000.0, cor, rotulo, lw)
    ax.set_ylim(bottom=0)
    legenda(ax)
    salvar(fig, saida, 'fig4_pacotes_portas')

    # ---- Tabela: media por fase -----------------------------------------
    if lista_fases:
        linhas = []
        for nome, ini, fim in lista_fases:
            reg = {'fase': nome, 'inicio_s': round(ini, 1), 'fim_s': round(fim, 1)}
            for (_, s, d, _, _), col in zip(series_portas(portas, dpid),
                                            ('p2_tx_Mbps', 'p1_rx_Mbps', 'p3_rx_Mbps')):
                w = s[(s['t'] > ini) & (s['t'] <= fim)]
                reg[col] = round(w['%s_kbps' % d].mean() / 1000.0, 3)
            if agg is not None:
                for proto in ('ICMP', 'TCP', 'UDP'):
                    w = agg[(agg['proto'] == proto) & (agg['t'] > ini) & (agg['t'] <= fim)]
                    reg[proto + '_Mbps'] = round(w['throughput_kbps'].mean() / 1000.0, 3) \
                        if len(w) else 0.0
            linhas.append(reg)
        tabela = pd.DataFrame(linhas)
        caminho = os.path.join(args.dir, 'resumo_fases.csv')
        tabela.to_csv(caminho, index=False)
        print('  tabela : %s' % caminho)
        print(tabela.to_string(index=False))

    # ---- Sobrecarga da coleta no canal de controle ----------------------
    ctrl_path = os.path.join(args.dir, 'controle.csv')
    if os.path.exists(ctrl_path):
        ctrl = pd.read_csv(ctrl_path)
        ctrl = ctrl[ctrl['dpid'] == dpid].sort_values('timestamp')
        # intervalo de coleta estimado pela mediana entre respostas de porta
        intervalo = ctrl.loc[ctrl['tipo'] == 'port', 'timestamp'].diff().median()
        res = (ctrl.groupby('tipo')
                   .agg(coletas=('bytes_reply', 'size'),
                        entradas_media=('entradas', 'mean'),
                        entradas_max=('entradas', 'max'),
                        bytes_media=('bytes_reply', 'mean'),
                        bytes_max=('bytes_reply', 'max'))
                   .round(1).reset_index())
        res['bytes_por_entrada'] = (res['bytes_media'] /
                                    res['entradas_media'].where(res['entradas_media'] > 0)).round(1)
        res['kbps_medio'] = (res['bytes_media'] * 8 / intervalo / 1000).round(3)
        caminho = os.path.join(args.dir, 'resumo_controle.csv')
        res.to_csv(caminho, index=False)
        print('\n  sobrecarga de controle (intervalo ~%.1f s): %s' % (intervalo, caminho))
        print(res.to_string(index=False))


if __name__ == '__main__':
    main()
