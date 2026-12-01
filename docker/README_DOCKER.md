# Rodando o projeto no Docker

Use este guia quando você não tiver uma VM Ubuntu. O container já traz Ryu 4.34, Mininet, Open vSwitch, iperf, pandas e matplotlib, nas versões que funcionam juntas.

## Requisitos

- **Docker Desktop** (Windows ou Mac) ou **Docker Engine** (Linux), com o `docker compose`.
- Windows: Docker Desktop com o backend **WSL 2** (o padrão).
- Cerca de 2 GB livres para a imagem.

## 1. Construir e subir o container

Na pasta do projeto (onde está o `docker-compose.yml`):

```bash
docker compose up -d --build
```

A primeira construção leva de 5 a 10 minutos. Depois disso, abra um terminal dentro do container:

```bash
docker compose exec sdn bash
```

Ao subir, o container mostra qual **datapath** do Open vSwitch ele vai usar:

| Datapath | Quando | Diferença |
|---|---|---|
| `kernel` | Host Linux com o módulo `openvswitch` (e a linha `/lib/modules` descomentada no compose) | Igual a uma VM, vazão alta |
| `user` | Docker Desktop no Windows/Mac (caso mais comum) | O OVS encaminha em espaço de usuário. O controlador e as mensagens OpenFlow são idênticos, só a vazão máxima é menor |

Para conferir o datapath a qualquer momento: `echo $MININET_DATAPATH`.

## 2. Caminho rápido: experimento completo num comando

Dentro do container:

```bash
bash docker/rodar_experimento.sh
```

O script sobe o Ryu, roda o roteiro (ICMP → TCP → TCP+UDP), encerra o Ryu e gera os gráficos. Os resultados aparecem na pasta `resultados/` **do seu computador**, porque a pasta do projeto é compartilhada com o container:

- `resultados/flow_stats.csv` e `resultados/port_stats.csv`: telemetria coletada pelo Ryu
- `resultados/ryu.log`: tudo o que o Ryu mostrou no terminal
- `resultados/iperf_*.txt` e `resultados/ping_h1.txt`: saídas do iperf e do ping
- `resultados/graficos/*.png` e `*.pdf`: figuras do artigo
- `resultados/resumo_fases.csv`: médias por fase

Variações:

```bash
INTERVALO=10 bash docker/rodar_experimento.sh   # intervalo de coleta do livro (10 s)
BW=0 bash docker/rodar_experimento.sh           # sem limite de banda nos enlaces
```

## 3. Caminho manual: para a demonstração do vídeo

Abra **dois terminais** no container (rode `docker compose exec sdn bash` em cada um).

**Terminal 1: Ryu**

```bash
MONITOR_INTERVAL=5 ryu-manager monitor_traffic.py
```

**Terminal 2: Mininet** (o comando do enunciado, com `datapath=user` no Docker Desktop)

```bash
mn -c
mn --topo single,3 --controller remote,ip=127.0.0.1,port=6653 \
   --switch ovs,protocols=OpenFlow13,datapath=$MININET_DATAPATH
```

Se o datapath for `user`, desligue o offload de checksum antes de gerar tráfego. Sem isso o TCP não funciona:

```
mininet> source docker/offload_off.mn
```

Depois, gere o tráfego normalmente:

```
mininet> h1 ping -c 10 h2
mininet> h2 iperf -s &
mininet> h2 iperf -s -u &
mininet> h1 iperf -c 10.0.0.2 -t 30 -i 2
mininet> h3 iperf -c 10.0.0.2 -u -b 10M -t 30
```

Os logs do Terminal 1 mostram a vazão mudando em tempo real.

**API REST:** do navegador do seu computador, abra `http://localhost:8080/monitor/ports`.

**Dica para a gravação:** dentro de um único `docker compose exec sdn bash`, o `tmux` (já instalado) divide a tela. Use `Ctrl+B` e depois `%` para dividir na vertical e `Ctrl+B` + seta para trocar de painel.

## 4. Desligar

```bash
exit                    # sai do container
docker compose down     # para e remove o container (a imagem fica pronta para a próxima vez)
```

## Problemas comuns

| Sintoma | Solução |
|---|---|
| `/bin/bash^M: bad interpreter` ou `$'\r': command not found` | O arquivo `.sh` ganhou quebra de linha do Windows. Rode `sed -i 's/\r$//' docker/*.sh` dentro do container |
| Ping funciona mas o iperf TCP trava em 0 | Faltou desligar o offload no modo `user`: `source docker/offload_off.mn` |
| `Error creating interface pair` ou `RTNETLINK answers: File exists` | Restos de uma execução anterior: `mn -c` |
| `Unable to contact the remote controller` | O Ryu precisa estar rodando antes do `mn` |
| Erro de `tc`/`htb` ao usar `--bw` | O kernel do host não tem o escalonador HTB. Use `BW=0` (sem limite de banda) |
| Porta 8080 já em uso no host | Troque para `"8081:8080"` no `docker-compose.yml` e acesse `localhost:8081` |
| `docker compose` não existe | Versões antigas usam `docker-compose` (com hífen) |
