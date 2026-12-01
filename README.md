# Telemetria Programável com Ryu: Traffic Monitor (OpenFlow 1.3)

Projeto final da disciplina **CPPGCC/CCN005: Tópicos Especiais em Redes de Computadores (SDN)**, PPGCC/UFPI (CSHNB), Prof. Dr. Rayner Gomes Sousa.

**Autores:** Crisly Maria Silva dos Santos e Erik Vinicius Lustosa da Silva.

Este repositório implementa e valida experimentalmente um **monitor de tráfego no plano de controle SDN**. Ele se baseia na aplicação `SimpleMonitor13` do Capítulo 3 ("Traffic Monitor") do livro oficial do Ryu. O controlador faz duas coisas:

1. funciona como **switch de aprendizagem L2** (OpenFlow 1.3, herdando `SimpleSwitch13`);
2. consulta os switches periodicamente, via uma **thread cooperativa** (`hub.spawn`), com `OFPFlowStatsRequest` e `OFPPortStatsRequest`, e calcula a **vazão instantânea** (kbit/s e Mbit/s) e a **taxa de pacotes** (pkt/s) por fluxo e por porta.

As métricas aparecem no terminal, são gravadas em **CSV** e ficam disponíveis em **JSON** por uma API REST (Northbound).

> Artigo (PDF): [`artigo/artigo.pdf`](artigo/artigo.pdf) · Vídeo: **[link do YouTube]**

---

## Sumário

- [Arquitetura](#arquitetura)
- [Resultados obtidos](#resultados-obtidos)
- [Estrutura do repositório](#estrutura-do-repositório)
- [Pré-requisitos e instalação](#pré-requisitos-e-instalação)
- [Reprodução passo a passo (modo manual)](#reprodução-passo-a-passo-modo-manual)
- [Reprodução automatizada e gráficos](#reprodução-automatizada-e-gráficos)
- [API REST (Northbound)](#api-rest-northbound)
- [Configuração](#configuração)
- [Como as taxas são calculadas](#como-as-taxas-são-calculadas)
- [Solução de problemas](#solução-de-problemas)
- [Referências](#referências)

---

## Arquitetura

```
 Northbound   curl / script / aplicação externa
                 │  HTTP GET /monitor/{ports,flows,config}  (JSON, porta 8080)
 ─────────────── ▼ ───────────────────────────────────────────────────────
 Plano de     ┌────────────────────── Ryu: monitor_traffic.py ─────────────┐
 controle     │ SimpleSwitch13 (herança)    hub.spawn(_monitor) a cada N s │
              │  · aprende MAC → porta       · OFPFlowStatsRequest         │
              │  · instala regras prio 1     · OFPPortStatsRequest         │
              │                             cálculo Δbytes/Δt → CSV/JSON   │
              └──────────────────────────▲─────────────────────────────────┘
 ─────────────── OpenFlow 1.3 (TCP 6653) │ ───────────────────────────────
 Southbound          FlowMod / PacketIn / Multipart Stats Request/Reply
                                         │
                            ┌────────────┴────────────┐
                            │      s1 (Open vSwitch)  │
                            └──┬──────────┬────────┬──┘
                          eth1 │     eth2 │   eth3 │
                              h1         h2       h3
                           10.0.0.1   10.0.0.2  10.0.0.3
```

**Granularidade das regras.** No livro, as regras casam apenas `in_port + eth_src + eth_dst`, e assim todo o tráfego entre dois hosts cai em um único contador. Por padrão (`MONITOR_GRANULARITY=l4`), este projeto instala regras que também casam `eth_type`, IPs, `ip_proto` e portas TCP/UDP. Com isso o monitor separa ICMP, TCP e UDP. Para reproduzir exatamente o comportamento do livro, use `MONITOR_GRANULARITY=l2`.

## Resultados obtidos

Experimento automático (`experimento.py`) no Docker Desktop (Windows, WSL 2, OVS em modo userspace), enlaces de 100 Mbit/s, coleta a cada 2 s. Dados completos em [`resultados_2s/`](resultados_2s/) e, com coleta a cada 10 s, em [`resultados_10s/`](resultados_10s/).

![Telemetria: vazão por porta, vazão por fluxo e taxa de pacotes por fluxo](resultados_2s/graficos/fig_telemetria.png)

| Medida | Valor |
|---|---|
| Vazão com o TCP sozinho (porta 1 rx / porta 2 tx) | 99,9 / 99,8 Mbit/s: o enlace até h2 satura |
| Com TCP e UDP disputando a porta 2 | TCP cai para 87,1 Mbit/s, UDP fica com 10,8 Mbit/s, porta 2 em 97,8 Mbit/s |
| Monitor vs. iperf | o monitor mede ~4% a mais no TCP e ~3% no UDP, exatamente os cabeçalhos Ethernet/IP/TCP-UDP, que o OpenFlow conta e o iperf não |
| Taxa de pacotes | ICMP 1 pkt/s, UDP ~890 pkt/s, TCP ~8.250 pkt/s |
| Sobrecarga da coleta | ~1.600 bytes por coleta (124 bytes por regra, 116 por porta): 6,4 kbit/s com T = 2 s e 1,3 kbit/s com T = 10 s |

## Estrutura do repositório

| Arquivo | Descrição |
|---|---|
| `monitor_traffic.py` | Aplicação Ryu: switch L2 + Traffic Monitor + exportação CSV + API REST (código comentado) |
| `experimento.py` | Roteiro automatizado no Mininet (ICMP → TCP → TCP+UDP), com registro das fases |
| `plot_resultados.py` | Gera os gráficos do artigo (PNG 300 dpi + PDF) e a tabela de médias por fase |
| `requirements.txt` | Dependências Python |
| `docker-compose.yml`, `docker/` | Ambiente pronto em container (Ryu + Mininet + OVS + iperf) e script de experimento num comando |
| `resultados_2s/`, `resultados_10s/` | Resultados dos experimentos com coleta a cada 2 s e a cada 10 s: CSV do monitor, `ryu.log`, saídas do iperf e do ping, gráficos |
| `artigo/` | Artigo no modelo SBC (`main.tex`, `referencias.bib`, figura e PDF) |

Ao rodar de novo, os resultados vão para `resultados/`.

## Pré-requisitos e instalação

Há duas formas de montar o ambiente:

- **Docker (mais simples):** `docker compose up -d --build` e pronto. Funciona no Windows, Mac e Linux. Veja **[docker/README_DOCKER.md](docker/README_DOCKER.md)**.
- **VM ou máquina Ubuntu:** instalação manual, descrita abaixo.

A instalação manual foi pensada para **Ubuntu 20.04 LTS** (máquina virtual). O Mininet nativo precisa do Open vSwitch no kernel Linux, então para o Windows use o Docker ou uma VM (VirtualBox/VMware).

| Software | Versão |
|---|---|
| Ubuntu | 20.04 LTS (Python 3.8). No 22.04+, ver a observação abaixo |
| Mininet | 2.3.0 (o pacote 2.2.2 do Ubuntu 20.04 não traz o módulo para Python 3; ver abaixo) |
| Ryu | 4.34 |
| eventlet | **0.30.2** (versões mais novas quebram o Ryu), com dnspython **1.16.0** |
| iperf | 2.x (`iperf`, não `iperf3`) |
| pandas + matplotlib | apenas para os gráficos |

```bash
# 1) Pacotes do sistema
sudo apt update
sudo apt install -y mininet openvswitch-switch iperf git curl python3-pip python3-venv
sudo service openvswitch-switch start

# 2) Ambiente virtual para o Ryu
python3 -m venv ~/ryu-venv
source ~/ryu-venv/bin/activate
pip install "setuptools==67.6.1" wheel     # setuptools novo quebra a instalação do Ryu
pip install --no-build-isolation -r requirements.txt

# API Python do Mininet para o experimento.py (o comando "mn" vem do apt)
sudo python3 -m pip install https://github.com/mininet/mininet/archive/refs/tags/2.3.0.tar.gz

# 3) Código
git clone <URL-DESTE-REPOSITORIO> traffic-monitor
cd traffic-monitor
```

> **Ubuntu 22.04 ou mais novo (Python ≥ 3.10):** o Ryu não é mantido desde 2020 e costuma falhar com Python 3.10+. Crie o venv com Python 3.9:
> `sudo add-apt-repository ppa:deadsnakes/ppa && sudo apt install python3.9 python3.9-venv`
> e depois `python3.9 -m venv ~/ryu-venv`.

## Reprodução passo a passo (modo manual)

Use **três terminais** na pasta do projeto.

**Terminal 1: controlador Ryu**

```bash
source ~/ryu-venv/bin/activate
MONITOR_INTERVAL=10 ryu-manager monitor_traffic.py
```

`MONITOR_INTERVAL=10` reproduz o intervalo do livro. Para gráficos com mais pontos, use `MONITOR_INTERVAL=2`.

**Terminal 2: topologia Mininet (comando do enunciado)**

```bash
sudo mn -c        # limpa execuções anteriores
sudo mn --topo single,3 --controller remote,ip=127.0.0.1,port=6653 \
        --switch ovsk,protocols=OpenFlow13
```

Para tornar a saturação visível, limite a banda dos enlaces acrescentando `--link tc,bw=100`.

**Geração de tráfego heterogêneo (no prompt `mininet>`):**

```bash
# ICMP leve
mininet> h1 ping -c 20 h2

# Servidores iperf em h2 (TCP e UDP)
mininet> h2 iperf -s &
mininet> h2 iperf -s -u &

# TCP de alta vazão h1 -> h2 por 30 s (relatório a cada 2 s)
mininet> h1 iperf -c 10.0.0.2 -t 30 -i 2

# UDP de 10 Mbit/s h3 -> h2 por 30 s
mininet> h3 iperf -c 10.0.0.2 -u -b 10M -t 30
```

Para ver **TCP e UDP disputando o mesmo enlace** (porta `s1-eth2`), dispare os dois clientes ao mesmo tempo, em segundo plano:

```bash
mininet> h1 iperf -c 10.0.0.2 -t 30 -i 2 > /tmp/tcp.txt &
mininet> h3 iperf -c 10.0.0.2 -u -b 10M -t 30 > /tmp/udp.txt &
```

**O que observar no Terminal 1** (a cada intervalo). Trecho real de [`resultados_2s/ryu.log`](resultados_2s/ryu.log), com TCP e UDP disputando a porta 2:

```
[t=  50.1s] FLUXOS  dpid=0000000000000001
 in proto origem                -> destino                out    pacotes        bytes    pkt/s            vazao
--- ----- --------------------- -> --------------------- ---- ---------- ------------ -------- ----------------
  1 ICMP  10.0.0.1              -> 10.0.0.2                 2         21         2058      0.0      0.00 kbit/s
  1 TCP   10.0.0.1:53852        -> 10.0.0.2:5001            2     145709    220601978   7348.1     89.00 Mbit/s
  2 ICMP  10.0.0.2              -> 10.0.0.1                 1         21         2058      0.0      0.00 kbit/s
  2 TCP   10.0.0.2:5001         -> 10.0.0.1:53852           1      76167      5041790   3859.1      2.04 Mbit/s
  3 UDP   10.0.0.3:35169        -> 10.0.0.2:5001            2       2686      4061232    892.6     10.80 Mbit/s

[t=  50.1s] PORTAS  dpid=0000000000000001
porta     rx-pkts     rx-bytes rx-err     tx-pkts     tx-bytes tx-err          rx-vazao         tx-vazao
-----  ---------- ------------ ------  ---------- ------------ ------  ---------------- ----------------
    1      145900    220835556      0       76289      5050790      0      88.89 Mbit/s      2.04 Mbit/s
    2       76289      5050718      0      148460    224685850      0       2.04 Mbit/s     99.53 Mbit/s
    3        2724      4092888      0          33         2534      0      10.79 Mbit/s      0.00 kbit/s
```

Os CSVs são gravados continuamente em `resultados/flow_stats.csv` e `resultados/port_stats.csv`. O arquivo `resultados/controle.csv` registra o tamanho, em bytes, de cada resposta de estatísticas, ou seja, a sobrecarga que a própria coleta causa no canal de controle.

## Reprodução automatizada e gráficos

O script `experimento.py` cria a mesma topologia e executa um roteiro com tempos fixos. Ele registra o início e o fim de cada fase em `resultados/eventos.csv`:

| Fase | Início (s) | Fim (s) | Tráfego |
|---|---|---|---|
| baseline | 0 | 10 | nenhum |
| icmp | 10 | 30 | `h1 ping h2` (1 pkt/s) |
| tcp | 30 | 61 | `h1 → h2` iperf TCP, 30 s |
| udp | 45 | 76 | `h3 → h2` iperf UDP 10 Mbit/s, 30 s (disputa com o TCP entre 45 e 61 s) |
| cooldown | 76 | 86 | nenhum |

```bash
# Terminal 1
source ~/ryu-venv/bin/activate
rm -rf resultados && MONITOR_INTERVAL=2 ryu-manager monitor_traffic.py

# Terminal 2
sudo mn -c
sudo python3 experimento.py            # enlaces de 100 Mbit/s (padrão)
# sudo python3 experimento.py --bw 0   # sem limite de banda, como o "mn" puro

# Depois do experimento (Ctrl+C no Ryu)
source ~/ryu-venv/bin/activate
python3 plot_resultados.py
```

Os arquivos ficam em `resultados/graficos/`:

| Figura | Conteúdo |
|---|---|
| `fig1_vazao_portas` | Vazão rx da porta 1 (h1), rx da porta 3 (h3) e tx da porta 2 (agregado entregue a h2). Mostra a saturação do enlace de h2 |
| `fig2_vazao_fluxos` | Vazão por fluxo, agregada por protocolo (TCP, UDP, ICMP), em escala log |
| `fig3_pacotes_fluxos` | Taxa de pacotes por protocolo (pkt/s), em escala log |
| `fig4_pacotes_portas` | Pacotes acumulados por porta (contadores OpenFlow) |
| `fig_telemetria` | Figura do artigo: as figuras 1 a 3 em três painéis com o mesmo eixo de tempo |

O script também gera `resultados/resumo_fases.csv`, com a média de cada métrica em cada fase, e `resultados/resumo_controle.csv`, com bytes por coleta, bytes por entrada e kbit/s de sobrecarga. Os dois servem para as tabelas do artigo.

## API REST (Northbound)

Com o Ryu rodando, em outro terminal:

```bash
curl -s http://127.0.0.1:8080/monitor/config   # intervalo, granularidade, switches ativos
curl -s http://127.0.0.1:8080/monitor/ports    # última coleta por porta (vazão rx/tx, erros)
curl -s http://127.0.0.1:8080/monitor/flows    # última coleta por fluxo (vazão, pkt/s)
```

Exemplo de resposta de `/monitor/ports`:

```json
{
  "0000000000000001": {
    "2": { "port_no": 2, "rx_bytes": 13110464, "tx_bytes": 623129818,
           "rx_kbps": 2010.4, "tx_kbps": 95612.7, "tx_errors": 0, "...": "..." }
  }
}
```

Esta é a interface que uma aplicação externa (um modelo de ML, um orquestrador ou um painel) usaria para consumir a telemetria.

## Configuração

Todas as opções são variáveis de ambiente lidas na inicialização do `ryu-manager`:

| Variável | Padrão | Efeito |
|---|---|---|
| `MONITOR_INTERVAL` | `10` | Intervalo de coleta (s) da thread `hub.spawn` |
| `MONITOR_OUTPUT_DIR` | `resultados` | Pasta dos CSV |
| `MONITOR_GRANULARITY` | `l4` | `l4`: regras por IP/protocolo/porta. `l2`: regras por MAC, como no livro |
| `FLOW_IDLE_TIMEOUT` | `30` | `idle_timeout` (s) das regras aprendidas (`0` = permanentes) |

## Como as taxas são calculadas

Para cada fluxo (ou porta), o monitor guarda a leitura anterior dos contadores acumulados e calcula:

```
vazão (kbit/s) = (byte_count_t − byte_count_{t−1}) × 8 / Δt / 1000
taxa  (pkt/s)  = (packet_count_t − packet_count_{t−1}) / Δt
```

O intervalo `Δt` vem preferencialmente da duração informada pelo **próprio switch** (`duration_sec + duration_nsec × 10⁻⁹`), e não do relógio do controlador. Assim o atraso variável do canal de controle não distorce a taxa. Se a duração não avançar, o monitor usa o relógio do controlador. Na primeira leitura de um fluxo, ou quando o contador zera porque a regra foi recriada, a taxa é a média desde a criação da regra.

## Solução de problemas

| Sintoma | Causa provável / solução |
|---|---|
| `ImportError: cannot import name 'ALREADY_HANDLED' from 'eventlet.wsgi'` | eventlet novo demais: `pip install eventlet==0.30.2` |
| Erro com `setuptools` / `get_script_args` ao instalar o Ryu | `pip install "setuptools==67.6.1"` antes de instalar o Ryu |
| `Unable to contact the remote controller at 127.0.0.1:6653` | O Ryu não está rodando, ou foi iniciado depois do Mininet. Inicie o Ryu primeiro |
| Hosts não se pingam | Rode `sudo mn -c` e reinicie. Confira `protocols=OpenFlow13` no comando do `mn` |
| `Address already in use` na porta 8080 ou 6653 | Outro `ryu-manager` aberto: `pkill -f ryu-manager` |
| Nenhum fluxo TCP/UDP aparece | Confira se `MONITOR_GRANULARITY` não está em `l2` |
| Vazão TCP na casa de Gbit/s | É esperado sem `--link tc,bw=...`, porque os enlaces virtuais não têm limite |
| `ModuleNotFoundError: No module named 'mininet'` ao rodar o `experimento.py` | Instale a API Python do Mininet 2.3.0: `python3 -m pip install https://github.com/mininet/mininet/archive/refs/tags/2.3.0.tar.gz` |
| `eventlet 0.30.2 depends on dnspython<2.0.0` | Use `dnspython==1.16.0`, como no `requirements.txt` |
| Avisos `sch_htb: quantum of class ... is big` ao criar os enlaces | Normais com enlaces de 100 Mbit/s; o limite de banda funciona |
| Pico absurdo (10¹³ Mbit/s) no fim de um gráfico antigo | Contador "indisponível" (2⁶⁴ − 1) enviado pelo OVS ao desmontar a rede; as versões atuais do monitor e do `plot_resultados.py` descartam esse valor |

## Referências

- Ryu SDN Framework, *Ryubook*, Cap. 3 "Traffic Monitor". https://book.ryu-sdn.org/en/html/traffic_monitor.html
- Open Networking Foundation, *OpenFlow Switch Specification v1.3*.
- Mininet. https://mininet.org/
