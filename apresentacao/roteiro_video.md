# Roteiro do vídeo: Telemetria Programável com Ryu (até 20 min)

**Formato exigido:** apresentação para a turma, com slides em tela cheia, câmera e áudio nítidos, e demonstração no terminal.

**Meta de tempo:** 19:30 no total, deixando 30 s de folga. Fale devagar, cerca de 130 palavras por minuto.

## O que vocês vão gravar

Vocês **não gravam o artigo**. O vídeo é uma **apresentação de slides**, com a câmera ligada num canto, como se fosse um seminário para a turma. No meio dela (bloco 2), a tela troca para o **terminal** e vocês **rodam a aplicação ao vivo**: sobem o Ryu, sobem o Mininet, geram o tráfego e mostram os logs mudando. Depois voltam para os slides.

| Parte | O que aparece na tela | Onde gravar |
|---|---|---|
| Blocos 1, 3 e 4 | Slides em tela cheia + câmera no canto | qualquer computador |
| Bloco 2 (demo) | Terminal com Ryu e Mininet rodando ao vivo + câmera no canto | **no notebook que tem o Docker** |

O mais simples é gravar tudo de uma vez no notebook do Docker, com o OBS Studio e duas cenas ("Slides" e "Terminal"), trocando de cena por atalho. Se preferirem gravar separado, gravem os slides num arquivo e a demo em outro e juntem num editor (por exemplo, o Clipchamp, que já vem no Windows).

| Bloco | Tempo | Conteúdo | Slides |
|---|---|---|---|
| 1 | 00:00 a 05:00 | Introdução conceitual e mensagens do Ryu | 1 a 5 |
| 2 | 05:00 a 12:00 | Demonstração no terminal (Mininet + iperf, logs ao vivo) e resultados | 6 a 8 + terminal |
| 3 | 12:00 a 18:00 | Trilha B: H-DLAFR e arquitetura proposta | 9 a 14 |
| 4 | 18:00 a 20:00 | SDN vs. tradicional e encerramento | 15 e 16 |

> **Divisão da dupla (sugestão, podem trocar):** Crisly apresenta os blocos 1 e 2 e Erik apresenta os blocos 3 e 4. Os dois aparecem na câmera na capa e no encerramento, como o professor exige para duplas.

Os números citados vêm do experimento automático com coleta a cada 2 s (`resultados_2s`). Na demo ao vivo, os valores variam um pouco; fale "cerca de".

---

## BLOCO 1: Introdução conceitual e mensagens do Ryu (00:00 a 05:00)

### Slide 1: Capa (00:00 a 00:30)

**Na tela:**
- Título: *Telemetria Programável com Ryu: Traffic Monitor e Integração com o H-DLAFR*
- Nome, PPGCC/UFPI (CSHNB), disciplina, Prof. Dr. Rayner Gomes Sousa
- Links do GitHub e do artigo (em fonte pequena no rodapé)

**Fala:**
> Olá, pessoal. Eu sou a Crisly, e este é o Erik. Neste vídeo vamos apresentar o projeto final de Redes Definidas por Software: a implementação de um monitor de tráfego no controlador Ryu, a validação dele no Mininet com tráfego real e uma proposta de arquitetura que integra esse monitor a um trabalho recente do SBRC 2026, o H-DLAFR.

### Slide 2: Por que monitorar, e o problema do modelo tradicional (00:30 a 01:30)

**Na tela:** três ícones (segurança, balanceamento, QoS). Abaixo, "Tradicional" com três itens:
- **SNMP:** contadores por interface, consulta a cada poucos minutos
- **NetFlow / sFlow:** dependem do fabricante, exportação atrasada ou amostrada
- **Sondas físicas:** caras e com visão só do ponto onde estão instaladas

**Fala:**
> Quase toda decisão de gerência depende de saber o que está passando na rede: detectar um ataque, balancear carga, garantir qualidade de serviço. No modelo tradicional, essa visibilidade vem de mecanismos embarcados nos equipamentos. O SNMP lê contadores por interface, normalmente a cada poucos minutos, e por isso não diz quais fluxos ocupam um enlace. NetFlow e sFlow dão visão por fluxo, mas dependem do fabricante, exportam com atraso ou com amostragem e precisam de um coletor dedicado. Sondas físicas são precisas, mas caras e locais. O ponto comum é que a medição fica separada de quem decide o encaminhamento.

### Slide 3: SDN e OpenFlow: os contadores já estão lá (01:30 a 02:30)

**Na tela:** diagrama com o controlador em cima, os switches embaixo e a seta "OpenFlow". Ao lado, uma tabela de fluxo com as colunas *match*, *ações* e **contadores** (destacada):
- Cada **regra** tem `packet_count`, `byte_count` e duração
- Cada **porta** tem `rx/tx_packets`, `rx/tx_bytes` e `rx/tx_errors`

**Fala:**
> Em SDN, o plano de controle sai do equipamento e vai para um controlador central, que programa os switches pelo OpenFlow. O detalhe que interessa aqui é que cada regra da tabela de fluxo mantém contadores de pacotes e de bytes, e cada porta mantém contadores de transmissão, recepção e erros. Como as regras de encaminhamento são os próprios fluxos, a visibilidade por fluxo já existe no switch. O controlador só precisa pedir esses dados. É exatamente isso que o Traffic Monitor do Ryu faz.

### Slide 4: As mensagens do Ryu, passo a passo (02:30 a 03:45)

**Na tela:** diagrama de sequência entre o Ryu e o switch:

```
Switch conecta  ──► EventOFPStateChange (MAIN) → guarda o datapath
hub.spawn(_monitor): a cada T segundos
   Ryu ──► OFPFlowStatsRequest  (todas as regras)
   Ryu ──► OFPPortStatsRequest  (OFPP_ANY: todas as portas)
   Ryu ◄── OFPFlowStatsReply    (match, out_port, packet_count, byte_count, duração)
   Ryu ◄── OFPPortStatsReply    (rx/tx bytes, pacotes, erros, duração)
Switch cai      ──► EventOFPStateChange (DEAD) → remove o datapath
```

**Fala:**
> O ciclo tem quatro peças. Primeiro, quando um switch se conecta, o evento EventOFPStateChange no estado MAIN faz a aplicação guardar o datapath dele. Segundo, uma thread cooperativa criada com hub.spawn roda um laço infinito: a cada T segundos ela manda para cada switch uma OFPFlowStatsRequest, que pede todas as regras, e uma OFPPortStatsRequest com OFPP_ANY, que pede todas as portas. Terceiro, as respostas chegam de forma assíncrona como OFPFlowStatsReply e OFPPortStatsReply, com os contadores acumulados e a duração. Quarto, se o switch cair, o estado DEAD tira ele da lista. A thread é cooperativa: ela não bloqueia o controlador e cede a vez no hub.sleep. Por isso a comutação dos pacotes continua normal enquanto o monitor trabalha.

### Slide 5: Cálculo da vazão e o que eu estendi (03:45 a 05:00)

**Na tela:** a fórmula em destaque:

R = 8 · (B<sub>k</sub> − B<sub>k−1</sub>) / (d<sub>k</sub> − d<sub>k−1</sub>)   (bit/s)

E a lista de extensões em relação ao livro:
1. Regras por **fluxo de transporte** (IP, protocolo e portas): separa ICMP, TCP e UDP
2. Intervalo medido pelo **relógio do switch**, não pelo do controlador
3. Respostas **multipart** reagrupadas
4. **Sobrecarga da coleta** medida em bytes
5. Exportação em **CSV e API REST/JSON**

**Fala:**
> Como os contadores são acumulados, a vazão é a diferença de bytes entre duas coletas, vezes oito, dividida pelo tempo entre elas. Um detalhe importante: eu uso como tempo a duração informada pelo próprio switch, e não o relógio do controlador. Assim, o atraso variável do canal de controle não distorce a taxa. Em relação ao código do livro, fiz cinco extensões. A principal é que, no livro, a regra casa só os endereços MAC, então todo o tráfego entre dois hosts cai num contador só. Na minha versão, a regra também casa IP, protocolo e porta, e o monitor separa ICMP, TCP e UDP. Além disso, o monitor reagrupa respostas que chegam fatiadas, mede quantos bytes a própria coleta gasta e exporta tudo em CSV e por uma API REST, que vai ser a interface com a aplicação externa no bloco 3.

---

## BLOCO 2: Demonstração prática (05:00 a 12:00)

### Slide 6: Setup experimental (05:00 a 05:45)

**Na tela:** à esquerda, a topologia `single,3`: h1 na porta 1, h2 na porta 2, h3 na porta 3, todos no switch s1, ligado ao controlador Ryu pela porta 6653. À direita, a tabela de fases:

| Tempo | Tráfego |
|---|---|
| 10 a 30 s | ping h1 → h2 |
| 30 a 61 s | iperf TCP h1 → h2 |
| 45 a 76 s | iperf UDP 10 Mbit/s h3 → h2 (disputa com o TCP) |

No rodapé: Ryu 4.34, OpenFlow 1.3, Open vSwitch, enlaces de 100 Mbit/s, Docker.

**Fala:**
> O cenário é a topologia pedida no enunciado: um switch e três hosts, com o Ryu como controlador remoto na porta 6653 e OpenFlow 1.3. Limitei os enlaces a 100 megabits por segundo para a saturação ficar visível. O teste tem três tipos de tráfego: um ping leve, depois um TCP de alta vazão de h1 para h2 e, no meio do TCP, um UDP de 10 megabits de h3 também para h2. Durante 15 segundos os dois disputam o mesmo enlace, a porta 2, e o monitor tem que mostrar isso. Agora vamos para o terminal.

### Demonstração no terminal (05:45 a 10:45)

#### Preparação (no notebook do Docker, antes de começar a gravar)

**1. Atualizar os arquivos.** Copie para a pasta do projeto no notebook do Docker as versões novas de `monitor_traffic.py`, `plot_resultados.py` e `docker\Dockerfile`, substituindo as antigas.

**2. Subir o container** (PowerShell, com o Docker Desktop aberto e mostrando "Engine running"):

```powershell
cd C:\Users\...\av_redes\av_redes
docker compose up -d
docker compose exec sdn bash
```

**3. Conferir o ambiente** (dentro do container, no prompt `root@...:/projeto#`):

```bash
sed -i 's/\r$//' *.py docker/*.sh docker/*.mn
python3 -c "import mininet.net; print('mininet ok')"
```

Se o segundo comando der `No module named 'mininet'`, instale de novo (leva uns 20 s):

```bash
python3 -m pip install --no-cache-dir --no-build-isolation https://github.com/mininet/mininet/archive/refs/tags/2.3.0.tar.gz
```

**4. Ensaiar uma vez** a sequência abaixo inteira, sem gravar, para conferir que tudo funciona. Depois saia (`exit` no Mininet, `Ctrl+C` no Ryu) e comece a gravação.

**5. Deixar a tela pronta:**
- Terminal maximizado, fonte grande (`Ctrl` + roda do mouse no Windows Terminal), tema escuro.
- Os comandos abaixo abertos num Bloco de Notas, fora da área gravada, para copiar e colar.

#### Sequência da demo (gravando)

**Abrir a tela dividida** (dentro do container):

```bash
tmux
```

Aperte `Ctrl+B` e depois `%`: a tela se divide em dois painéis. Para trocar de painel, `Ctrl+B` e depois a seta (← ou →). O painel da **esquerda** é o Ryu e o da **direita** é o Mininet.

| Tempo | Painel | Comando (copiar e colar) | Fala / o que apontar |
|---|---|---|---|
| 05:45 | Esquerda (Ryu) | `mn -c` | "Primeiro limpo restos de execuções anteriores." |
| 05:50 | Esquerda (Ryu) | `MONITOR_INTERVAL=5 ryu-manager monitor_traffic.py` | "Subo o controlador com o meu monitor, coletando a cada 5 segundos." Mostre a linha *TrafficMonitor13 iniciado*. |
| 06:05 | Direita (Mininet) | `mn --topo single,3 --link tc,bw=100 --controller remote,ip=127.0.0.1,port=6653 --switch ovs,protocols=OpenFlow13,datapath=user` | "É o comando do enunciado, com duas diferenças: limito os enlaces a 100 megabits, para a saturação aparecer, e uso datapath=user, porque no Docker o Open vSwitch roda em espaço de usuário." Aponte *switch conectado* no painel do Ryu. Os avisos `sch_htb: quantum ... is big` são normais. |
| 06:35 | Direita | `source docker/offload_off.mn` | "Detalhe do modo userspace: desligo o offload de checksum nos hosts, senão o TCP não funciona." |
| 06:45 | Direita | `h1 ping -c 8 h2` | "Tráfego leve, um ping por segundo." Aponte no Ryu a linha **ICMP 10.0.0.1 → 10.0.0.2**, com ~1 pkt/s e menos de 1 kbit/s. |
| 07:15 | Direita | `sh ovs-ofctl -O OpenFlow13 dump-flows s1` | "Estas são as regras que o controlador instalou no switch. Cada uma casa IP, protocolo e porta, e já traz os contadores n_packets e n_bytes. São eles que o monitor lê." |
| 07:40 | Direita | `h2 iperf -s &` | "Servidor TCP em h2." |
| 07:45 | Direita | `h2 iperf -s -u &` | "Servidor UDP em h2." |
| 07:50 | Direita | `h1 iperf -c 10.0.0.2 -t 40 -i 5 > /tmp/tcp.txt &` | "TCP de h1 para h2 por 40 segundos, em segundo plano." Espere duas coletas do Ryu (10 s). |
| 08:00 | Esquerda | (só observar) | Aponte a linha **TCP 10.0.0.1:xxxxx → 10.0.0.2:5001** com cerca de 95 a 100 Mbit/s e, em PORTAS, a **porta 1 rx** e a **porta 2 tx** no mesmo valor. "O enlace até h2 está saturado." Aponte também a linha de volta, **10.0.0.2:5001 → 10.0.0.1**, com uns 2 Mbit/s: são os ACKs do TCP. |
| 08:30 | Direita | `h3 iperf -c 10.0.0.2 -u -b 10M -t 20` | "Agora h3 manda 10 megabits de UDP também para h2, disputando a mesma porta." Este comando fica 20 s rodando; use esse tempo para apontar o painel do Ryu. |
| 08:40 | Esquerda | (só observar) | Aponte o **UDP 10.0.0.3 → 10.0.0.2** com ~10,8 Mbit/s, o **TCP caindo para cerca de 87 Mbit/s** e a **porta 2 tx ainda perto de 100**. "O monitor mostra a redistribuição: o UDP não recua e o TCP cede banda. Com SNMP eu só veria a porta 2 cheia, sem saber quem está nela." |
| 09:00 | Direita | (aguardar o fim do UDP) | Aponte o relatório final do iperf UDP: ~10,5 Mbit/s e perda perto de 0%. "O iperf mede 10,5 e o monitor 10,8: a diferença são os cabeçalhos, que o OpenFlow conta e o iperf não." |
| 09:20 | Direita | `h3 iperf -c 10.0.0.2 -u -b 10M -t 15 > /tmp/udp2.txt &` | "Gero mais um pouco de tráfego para consultar a API." |
| 09:25 | Direita | `sh curl -s localhost:8080/monitor/ports \| head -40` | "A mesma telemetria em JSON, pela API REST na porta 8080. É por aqui que uma aplicação externa, como o H-DLAFR do bloco 3, consumiria os dados." Aponte `tx_kbps` da porta 2. |
| 10:00 | Direita | `sh cat /tmp/tcp.txt` | Quando o TCP terminar (40 s depois de iniciado): "O relatório do iperf TCP, com a queda de vazão no momento em que o UDP entrou." |
| 10:20 | Direita | `exit` | "Encerro a topologia." |
| 10:25 | Esquerda | `Ctrl+C` | "E paro o controlador. Os dados de toda a execução ficaram gravados em CSV." |

Para sair do tmux depois da gravação: `exit` em cada painel.

**Se algo der errado durante a gravação:**

| Problema | O que fazer |
|---|---|
| `Unable to contact the remote controller` | O Ryu não estava rodando. Saia do Mininet (`exit`), rode `mn -c`, suba o Ryu e depois o Mininet de novo |
| `Error creating interface pair` ou `File exists` | `exit` no Mininet, `mn -c` e suba de novo |
| TCP fica em 0 | Faltou o `source docker/offload_off.mn` |
| Porta 8080 ocupada | Há outro Ryu aberto: `pkill -f ryu-manager` |

**Plano B:** se a demo travar de vez, rode o experimento automático (`bash docker/rodar_experimento.sh`, cerca de 2 minutos) e, enquanto ele roda, abra outro terminal com `docker compose exec sdn bash` e mostre o log ao vivo com `tail -f resultados/ryu.log`. Também é uma execução real ao vivo.

### Slide 7: Resultado: vazão por porta (10:45 a 11:25)

**Na tela:** `resultados_2s/graficos/fig1_vazao_portas.png` em tela cheia.

**Fala:**
> Este é o experimento automático completo, com coleta a cada 2 segundos. Em azul, a recepção na porta 1, que é o TCP de h1. Em laranja, a porta 3, que é o UDP de h3. Em verde, a transmissão na porta 2, que é tudo o que chega em h2. Quando o UDP entra, aos 45 segundos, a porta 2 continua perto de 98 Mbit/s, o limite do enlace, e o TCP cai de 100 para cerca de 87 Mbit/s, deixando espaço para os 10,8 do UDP. Isso é a saturação aparecendo na telemetria.

### Slide 8: Resultado: fluxos por protocolo e custo da coleta (11:25 a 12:00)

**Na tela:** `resultados_2s/graficos/fig3_pacotes_fluxos.png` e, ao lado, um quadro: "Sobrecarga da coleta: cerca de 1.600 bytes por coleta, 6,4 kbit/s a cada 2 s (1,3 kbit/s a cada 10 s), 124 bytes por regra".

**Fala:**
> Por fluxo, em escala log, dá para ver quase quatro ordens de grandeza: o ping a 1 pacote por segundo, o UDP a uns 890 e o TCP a uns 8 mil. E a própria coleta custou cerca de 1.600 bytes por rodada, o que neste cenário pequeno é desprezível. Mas esse valor cresce com o número de regras, e isso volta na discussão.

---

## BLOCO 3: Trilha B: H-DLAFR e arquitetura proposta (12:00 a 18:00)

### Slide 9: O artigo escolhido (12:00 a 13:00)

**Na tela:**
- *Agregação Dinâmica de Enlaces e Redistribuição de Fluxos em Redes SDN Híbridas (H-DLAFR)*
- Reiznautt e Fonseca (UNICAMP), SBRC 2026, DOI 10.5753/sbrc.2026.19210
- Problema: uma rede **híbrida**, com switches SDN e switches legados.
- O LACP exige enlaces iguais e configuração manual, e distribui os fluxos por *hash*, sem olhar o uso real.
- A agregação dinâmica em SDN supõe que os dois lados do LAG são SDN.

**Fala:**
> Na Trilha B, escolhi um artigo do SBRC 2026, da UNICAMP: o H-DLAFR. O cenário é muito realista. A maioria das empresas não troca toda a rede por SDN de uma vez, e acaba com uma rede híbrida, com switches OpenFlow convivendo com switches legados. Para ganhar capacidade entre eles, usa-se agregação de enlaces, o LAG. O padrão, o LACP, exige enlaces iguais, é configurado à mão e distribui os fluxos por um hash dos endereços, sem olhar o uso real. No artigo, isso fez dois fluxos pesados caírem no mesmo enlace enquanto o outro ficava subutilizado. E as soluções dinâmicas que já existem em SDN supõem que os dois lados do LAG são programáveis, o que não vale numa rede híbrida.

### Slide 10: Como o H-DLAFR funciona (13:00 a 14:15)

**Na tela:** diagrama simples com o switch SDN (OVS), o LAG de vários enlaces e o switch legado (Dell). Ao lado:
- **Três módulos:**
  - *agregação*: detecta LAGs sem LACP, ao ver *broadcast* do mesmo MAC chegando por portas diferentes
  - *fluxo*: monitora as estatísticas e realoca fluxos
  - *falhas*: testa os membros periodicamente
- Política **H-LARP** a cada **5 s**: membro **≥ 80%** está sobrecarregado e **≤ 30%** está subutilizado. Fluxos vão para os membros menos usados.
- Migração: atualiza a regra OpenFlow e envia um quadro **RARP** para o switch legado reaprender o MAC na nova porta
- Resultado (2×1 Gbps): LACP com **~1,2–1,3 Gbps**; H-LARP **perto de 2 Gbps**

**Fala:**
> O H-DLAFR tem três módulos. O de agregação descobre os LAGs sozinho, sem LACP: quando o controlador vê o mesmo endereço MAC chegando por portas diferentes, ele testa se há um caminho comum e agrupa essas portas. O de falhas testa os membros periodicamente. E o de fluxo é o que interessa aqui: a cada 5 segundos, a política H-LARP lê as estatísticas OpenFlow e classifica cada enlace. Acima de 80% ele está sobrecarregado, abaixo de 30% está subutilizado, e os fluxos são movidos para os enlaces menos usados. O truque para a parte legada é o seguinte: o switch tradicional não fala OpenFlow, então, quando um fluxo muda de enlace, o controlador envia um quadro RARP pela nova porta, e o switch legado reaprende o endereço MAC ali. Num testbed físico, com Open vSwitch e um switch Dell e dois enlaces de 1 gigabit, o LACP ficou em torno de 1,2 a 1,3 gigabit, e o H-LARP chegou perto dos 2 gigabits ideais.
>
> Repare no que está no coração do H-DLAFR: um laço de consulta periódica de estatísticas OpenFlow a cada 5 segundos, num controlador também derivado do simple_switch do Ryu. É exatamente o que o Traffic Monitor faz. E tem um detalhe importante: o artigo não diz quais mensagens usa, como calcula a ocupação, como escolhe o fluxo a migrar, nem quanto essa coleta custa. É essa lacuna que a minha proposta preenche.

### Slide 11: Arquitetura proposta em 3 camadas (14:15 a 15:45)

**Na tela:** o diagrama da Figura de arquitetura do artigo, com a caixa da aplicação preenchida como "H-LARP / H-DLAFR". Revele cada camada com uma animação, de baixo para cima.

**Fala:**
> A proposta é desacoplar o monitoramento da decisão, em três camadas. Embaixo, no **Southbound**, ficam os switches OpenFlow com os membros do LAG. O controlador consulta as estatísticas de porta e de fluxo por OpenFlow 1.3, sem nenhum agente extra no switch. No meio, no **plano de controle**, o Ryu roda o Traffic Monitor, que calcula a vazão de cada membro do LAG e de cada fluxo, mais a comutação e o módulo que instala as regras de migração. Em cima, no **Northbound**, a política H-LARP vira uma aplicação que lê a telemetria pela API REST em JSON, decide o que migrar e devolve a decisão ao controlador. É o laço tracejado, que vira FlowMod e RARP. O ganho é que o mesmo monitor serve ao H-LARP, a um painel de operação e a qualquer outra aplicação, e a política pode ser trocada sem mexer na coleta.

### Slide 12: O que cada métrica alimenta (15:45 a 16:30)

**Na tela:** uma tabela.

| Métrica do Traffic Monitor | Uso no H-DLAFR |
|---|---|
| `tx/rx_bytes` por porta do LAG | Ocupação u = max(R<sub>tx</sub>, R<sub>rx</sub>) / C, comparada a 80% e 30% |
| `byte_count` por regra (par de MACs) | Qual fluxo migrar e se ele cabe no destino |
| `rx/tx_errors` e `dropped` | Sinal passivo que complementa os testes do módulo de falhas |
| `curr_speed` (PortDesc) | Capacidade C, permitindo membros de velocidades diferentes |
| Séries em CSV | Calibrar os limiares e treinar a política com ML (trabalho futuro dos autores) |

Critério proposto: migrar o **maior fluxo que caiba** no membro menos usado sem passar de 80%.

**Fala:**
> Na prática, a vazão por porta, dividida pela capacidade do enlace, dá a ocupação que o H-LARP compara com os limiares. E a porta mostra os dois sentidos, inclusive o tráfego de volta, que é decidido pelo switch legado e que o controlador só enxerga por esses contadores. A vazão por regra diz qual fluxo mover. Como o artigo não define o critério, eu proponho um: mover o maior fluxo que caiba no membro menos usado sem passar de 80%. Um detalhe: o H-DLAFR usa regras por par de MACs, então nessa integração o monitor roda no modo L2. Se eu espalhasse fluxos de um mesmo MAC por enlaces diferentes, o switch legado veria esse MAC pulando de porta e ficaria reaprendendo o tempo todo. Por fim, falta ao meu monitor a capacidade C do enlace, que vem do OFPPortDescStatsRequest.

### Slide 13: Pontos fortes (16:30 a 17:15)

**Na tela:**
1. **Visibilidade por fluxo nativa:** sem sondas, os contadores já estão nas regras.
2. **Granularidade e frequência programáveis:** o intervalo e os campos de casamento são parâmetros de software.
3. **Laço fechado e desacoplado:** quem mede é quem atua, e a API REST permite trocar a política sem mexer na coleta.

**Fala:**
> Três pontos fortes. O primeiro é a visibilidade por fluxo sem nenhum hardware extra, porque os contadores já existem nas regras. O segundo é que tudo é programável: posso trocar o intervalo ou a granularidade sem tocar no switch. O terceiro é o laço fechado: o controlador que mede é o mesmo que migra o fluxo. Isso encurta o tempo entre detectar a saturação e agir. Com SNMP mais um sistema separado de configuração, esse caminho seria bem mais longo.

### Slide 14: Pontos vulneráveis (17:15 a 18:00)

**Na tela:**
1. **Sobrecarga no canal de controle:** a resposta de fluxos cresce com o número de regras. Com 10 mil regras a cada 2 s, são cerca de 5 Mbit/s por switch.
2. **Atraso de amostragem e oscilação:** com coleta a cada 5 s, a decisão usa dados de até 5 s atrás. Há risco de migrações de ida e volta, e o artigo não define tempo mínimo entre migrações.
3. **Escala e granularidade:** avaliado com 1 switch SDN e 5 fluxos. Regras por MAC fazem todo o tráfego para um host voltar pela mesma porta do switch legado.

Mitigação: pedir **estatísticas de fluxo só da porta congestionada** (filtro `out_port`).

**Fala:**
> E três pontos vulneráveis. Primeiro, a sobrecarga: a resposta de estatísticas de fluxo cresce com o número de regras. Com dez mil regras a cada dois segundos, são uns 5 megabits por segundo só de telemetria por switch. Os próprios autores pedem um controlador perto do switch quando há muitos fluxos, mas não medem esse custo. Segundo, o atraso: com coleta a cada 5 segundos, o H-LARP decide com dados de até 5 segundos atrás. No cenário do artigo há fluxos com taxa em ciclos, e isso pode fazer um fluxo ir e voltar entre os enlaces. A faixa entre 30% e 80% amortece um pouco, mas o artigo não define um tempo mínimo entre migrações. Uma média móvel na vazão ajudaria. Terceiro, a escala: a avaliação foi feita com um switch SDN e cinco fluxos, e a granularidade por MAC limita o balanceamento, porque todo o tráfego para um mesmo host volta pela mesma porta do switch legado. Uma mitigação simples que proponho para o primeiro ponto: as estatísticas de porta são baratas, então eu consulto as portas sempre e só peço as estatísticas de fluxo da porta que passou de 80%, usando o filtro out_port da própria requisição OpenFlow. Assim, o custo maior só aparece quando há uma decisão a tomar.

---

## BLOCO 4: Discussão SDN vs. tradicional e encerramento (18:00 a 20:00)

### Slide 15: SDN vs. tradicional (18:00 a 19:10)

**Na tela:** a tabela comparativa do artigo, em versão enxuta:

| | SNMP | NetFlow/sFlow | OpenFlow (este trabalho) |
|---|---|---|---|
| Granularidade | interface | fluxo / amostra | regra definida pelo controlador |
| Atraso | minutos | timeout do fluxo / amostragem | intervalo T (segundos) |
| Custo | baixo | equipamento + coletor | canal de controle, ∝ regras / T |
| Programável? | não | pouco | totalmente, em execução |

**Fala:**
> Fechando a comparação: o SNMP é barato, mas só vê interfaces e em minutos. NetFlow e sFlow veem fluxos, mas com atraso ou amostragem e presos ao fabricante. A coleta via OpenFlow junta a granularidade por fluxo com a consulta sob demanda, e quem define essa granularidade é o software. No experimento, isso permitiu ver o TCP cedendo banda para o UDP, algo que o SNMP mostraria só como "porta 2 cheia". O preço é que o custo da medição vai para o canal de controle e para o controlador, e a resolução fica presa ao intervalo de consulta.

### Slide 16: Conclusão (19:10 a 19:40)

**Na tela:**
- Traffic Monitor funcional: OpenFlow 1.3, hub.spawn, vazão e pkt/s por fluxo e por porta, CSV e REST
- Validação no Mininet: saturação e disputa TCP × UDP visíveis
- Arquitetura proposta para o H-DLAFR em 3 camadas
- Links: GitHub, artigo · "Obrigado!"

**Fala:**
> Resumindo: implementei e validei um monitor de tráfego no Ryu que mede vazão e pacotes por fluxo e por porta e exporta tudo por API. Mostrei que ele captura a saturação e a disputa entre fluxos, e propus como ele pode ser o módulo de monitoramento do H-DLAFR. O código, o README para reproduzir e o artigo estão nos links. Obrigado pela atenção!

---

## Checklist de gravação

- [ ] **OBS Studio**: cena "Slides" (tela cheia com a câmera pequena no canto) e cena "Terminal" (terminal em tela cheia com a câmera no canto). Troque de cena com atalho.
- [ ] Gravar em 1080p, com microfone de headset ou lapela (o microfone do notebook capta eco).
- [ ] Terminal com fonte grande, tema escuro com bom contraste e `clear` antes de cada comando.
- [ ] Ensaiar uma vez cronometrando. Se passar de 19:30, corte primeiro as falas dos slides 2 e 8.
- [ ] Depois de enviar ao YouTube como **Não listado**, coloque o link no artigo (primeira página) e no README.
