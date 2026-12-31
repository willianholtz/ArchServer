# ArchServer

GUI em **Python + PySide6 (Qt6)** para criar e gerenciar um servidor **Arch Linux** de forma simples, visual e segura.

> Status: **MVP / em desenvolvimento**. O projeto nasce com base sólida (UI + arquitetura + separação de privilégios) e as funções de servidor serão implementadas por etapas.

## Objetivo

Facilitar a configuração de um servidor Arch Linux para quem quer fazer pela interface, sem depender de decorar comandos. O foco é ser **simples, intuitivo e elegante**, rodando em **qualquer ambiente gráfico** (KDE, GNOME, XFCE, etc.).

## Princípios

- **Não mexe na sua máquina sem pedir**: nenhuma alteração de config/serviço é aplicada automaticamente.
- **Privilégio só quando necessário**: ações que exigem root pedem elevação (ex.: `pkexec`) no momento da ação, com confirmação.
- **Transparente**: a GUI mostra o que vai ser executado/gravado antes de aplicar.
- **Diagnóstico primeiro**: quando algo não sobe, a interface aponta logs e causas prováveis.
- **Arch-first**: feito pensando no Arch Linux (systemd, pacman, nftables).

## Funcionalidades planejadas

### 1) DHCP (fácil)
- Criar/editar servidor DHCP (interface, faixa, gateway, DNS, lease).
- Ativar/desativar e ver status do serviço.
- Perfis básicos para subir rápido.

### 2) Diagnóstico (quando não sobe)
- Ver status do serviço (`systemctl status`), logs (`journalctl`) e erros comuns.
- Checagens: interface de rede, porta em uso, conflito de serviço, sintaxe de config.
- Sugestões objetivas do que corrigir.

### 3) Arquivos necessários (CMD e versão desktop)
- Listar pacotes/arquivos necessários por função (servidor mínimo/CLI e desktop).
- Indicar o que falta e oferecer instalação (com confirmação + root).
- Funcionar tanto em servidor “puro” (linha de comando) quanto em desktop.

### 4) Samba (compartilhamento)
- Criar/editar compartilhamentos pela GUI.
- Controle de acesso por usuário/grupo.
- **Veto de pastas** (pastas bloqueadas/ocultas por regra) e permissões.
- Ativar/desativar serviço e validar config (`testparm`).

### 5) Firewall (nftables)
- Gerenciar regras com **nftables** (padrão atual do Arch).
- Abrir/fechar portas, permitir por interface/rede.
- Perfis simples (servidor doméstico, básico, etc.).
- (Compatibilidade/visualização de iptables pode ser avaliada depois.)

### 6) Veto de sites
- Bloqueio de domínios/sites (DNS/hosts ou firewall, conforme o modo escolhido).
- Lista de bloqueio gerenciável pela GUI.
- Base preparada para integrar solução de terceiro quando fizer sentido.

### 7) Outros serviços (futuro)
- Base preparada para outros tipos de servidor (DNS local, NTP, etc.).

## Como funciona (arquitetura)

```
src/archserver/
  ui/           # interface Qt (páginas: dashboard, dhcp, samba, firewall, diagnóstico)
  services/     # lógica por serviço (gera config, valida, monta ações)
  core/         # modelos, execução de comandos, privilégio (pkexec), utilitários
scripts/
  archserver-root-helper.py  # helper executado como root APENAS quando solicitado
```

- A **UI** nunca grava arquivo de sistema direto.
- A **camada de serviço** gera o plano (diff/config/comandos).
- O **helper privilegiado** aplica o plano somente após confirmação do usuário.

## Requisitos

- Arch Linux (alvo principal)
- Python 3.11+
- PySide6 (Qt6)
- Para aplicar configurações: polkit/pkexec e os pacotes do serviço usado (ex.: `dnsmasq`/`kea`, `samba`, `nftables`)

## Rodando em desenvolvimento

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e .
archserver
```

> Em desenvolvimento, a GUI pode abrir sem root; ações privilegiadas pedirão elevação quando você confirmar.

## Segurança

- Sem execução automática de mudanças no boot.
- Sem alterar config da máquina só por abrir o app.
- Ações de root são explícitas, auditáveis e limitadas ao necessário.
- O projeto evita expor dados sensíveis em logs.

## Roadmap

- [ ] Esqueleto da GUI (navegação + páginas)
- [ ] Camada de privilégio (pkexec) + preview de mudanças
- [ ] DHCP (backend inicial + validação + diagnóstico)
- [ ] Samba (compartilhamentos + permissões + veto de pastas)
- [ ] nftables (regras básicas + perfis)
- [ ] Veto de sites
- [ ] Modo remoto (planejado)

## Contribuição

Projeto em estágio inicial. Issues e PRs são bem-vindos quando o repositório estiver público.

## Licença

MIT — veja [LICENSE](LICENSE).
