# ArchServer

GUI em **Python + PySide6 (Qt6)** para criar e gerenciar um servidor **Arch Linux** de forma simples, visual e segura.

> Status: **em desenvolvimento (MVP evolutivo)**. Já possui módulos funcionais de diagnóstico/planejamento e aplicação assistida com confirmação + privilégio.

## Objetivo

Facilitar a configuração de um servidor Arch Linux sem depender de decorar comandos. O foco é ser **simples, intuitivo e elegante**, rodando em **qualquer ambiente gráfico** (KDE, GNOME, XFCE, etc.).

## Princípios

- **Não mexe na sua máquina sem pedir**: nenhuma alteração de config/serviço é aplicada automaticamente.
- **Privilégio só quando necessário**: ações que exigem root pedem elevação (ex.: `pkexec`) no momento da ação, com confirmação.
- **Transparente**: a GUI mostra prévia do que será executado/gravado antes de aplicar.
- **Diagnóstico primeiro**: quando algo não sobe, a interface mostra status/logs e causas prováveis.
- **Arch-first**: feito pensando no Arch Linux (systemd, pacman, nftables).

## Funcionalidades

- **Visão geral**: painel com estado dos módulos, interfaces, alertas e última atualização.
- **DHCP (dnsmasq)**: validação, prévia do config, backup/restore e aplicação assistida.
- **Adblock (DNS)**: bloqueio de anúncios/rastreadores para a rede inteira via dnsmasq (`address=/dominio/0.0.0.0`, domínio + subdomínios). Baixa listas de fontes http(s) para o cache do usuário (ex.: StevenBlack, Peter Lowe), aceita fontes customizadas e whitelist, mostra prévia e só aplica com confirmação + privilégio. Avisa quando os clientes não usam este servidor como DNS ou quando o `conf-dir=/etc/dnsmasq.d` não está ativo (situações em que o bloqueio não teria efeito).
- **Samba**: compartilhamentos (bloco gerenciado no smb.conf), usuários Samba, veto de arquivos, validação com `testparm`.
- **Firewall (nftables)**: tabela própria do ArchServer (sem `flush ruleset`), perfis/regras, validação com `nft -c`.
- **Rede**: diagnóstico de interfaces/IP/rotas/DNS/gerenciador; planejamento IPv4/IPv6. Aplicação automática segura apenas para NetworkManager identificado (com aviso de risco).
- **Diagnóstico**: checagens de rede/serviços/dependências, testes de conectividade e exportação de relatório TXT/JSON.
- **Configurações**: preferências locais (tema, iniciar maximizado, confirmação, pasta de exportação).
- **Ajuda/Sobre**: guia de uso, segurança e limitações.

## Requisitos

- Arch Linux (alvo principal)
- Python 3.11+
- PySide6 (Qt6)
- Para aplicar configurações: polkit/pkexec e pacotes do serviço usado (`dnsmasq`, `samba`, `nftables`, `iproute2`, etc.)
- Adblock: rede (para baixar as listas) e `dnsmasq` lendo `/etc/dnsmasq.d` (`conf-dir` em `/etc/dnsmasq.conf`)

## Instalação (desenvolvimento)

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
archserver
```

A GUI roda **sempre como usuário comum**; o privilégio fica por conta do helper chamado via `pkexec` no momento de cada ação. O botão *Conceder privilégio (pkexec)* só pré-autoriza para não repetir a senha.

## Segurança

- Sem execução automática de mudanças no boot.
- Sem alterar config do sistema só por abrir o app.
- Operações administrativas exigem confirmação + privilégio.
- Helper privilegiado valida planos/comandos/caminhos permitidos (não executa comandos arbitrários).
- Adblock: o download das listas acontece **como usuário comum** (cache local em `~/.cache/archserver/adblock`); o helper só aceita gravar o conf do dnsmasq com conteúdo estrito (linhas `address=/dominio/0.0.0.0` ou comentários) e com limite de tamanho — um plano forjado com conteúdo arbitrário é rejeitado.
- Relatórios/diagnósticos não incluem senhas/tokens/chaves.

## Limitações conhecidas

- Projeto em desenvolvimento: validar em ambiente Arch real antes de uso em produção.
- Rede: aplicação automática segura focada em NetworkManager identificado; rollback de rede não é garantido automaticamente.
- `nft -c` e algumas validações dependem das ferramentas instaladas/permissões do ambiente.
- Tema “seguir sistema” usa estilo Qt/Fusion (pode não ser idêntico ao tema nativo).
- Adblock: só tem efeito se os clientes usarem **este servidor** como DNS (o DHCP precisa distribuir o IP dele) e se o dnsmasq ler `/etc/dnsmasq.d` (`conf-dir=/etc/dnsmasq.conf`); a GUI detecta e avisa nas duas situações. Leituras que exigem root (`nft list ruleset`, `pdbedit -L`, `journalctl` de unidades do sistema) aparecem limitadas quando a GUI não tem privilégio.

## Licença

MIT — veja [LICENSE](LICENSE).
