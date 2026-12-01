# Ambiente completo para o projeto: Ryu 4.34 + Mininet + Open vSwitch + iperf
# Ubuntu 20.04 -> Python 3.8, a versao mais segura para o Ryu (sem manutencao desde 2020).
FROM ubuntu:20.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
        mininet openvswitch-switch openvswitch-common \
        iperf iputils-ping iproute2 net-tools ethtool kmod \
        python3 python3-pip python3-dev build-essential \
        curl sudo tmux nano less ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Ryu nao instala com setuptools/eventlet recentes: as versoes sao fixadas e a
# instalacao e feita sem "build isolation" para usar o setuptools fixado.
COPY requirements.txt /tmp/requirements.txt
RUN python3 -m pip install --no-cache-dir --upgrade "pip<24.1" \
    && python3 -m pip install --no-cache-dir "setuptools==67.6.1" wheel \
    && python3 -m pip install --no-cache-dir --no-build-isolation -r /tmp/requirements.txt

# O pacote "mininet" do Ubuntu 20.04 (2.2.2) nao traz o modulo para o Python 3.
# A API Python vem do codigo-fonte do Mininet 2.3.0 (o mnexec continua o do apt).
RUN python3 -m pip install --no-cache-dir --no-build-isolation \
        https://github.com/mininet/mininet/archive/refs/tags/2.3.0.tar.gz \
    && python3 -c "import mininet.net; print('mininet', mininet.net.VERSION)"

COPY docker/entrypoint.sh /usr/local/bin/entrypoint.sh
# remove CRLF caso o repositorio tenha sido clonado no Windows
RUN sed -i 's/\r$//' /usr/local/bin/entrypoint.sh && chmod +x /usr/local/bin/entrypoint.sh

WORKDIR /projeto
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
CMD ["bash"]
