# Changelog

Histórico do ArchServer — o que mudou, quando e por quê. Complementa o Caderno de Mudanças da máquina (histórico global).

## 2026-12-31

### Módulo Adblock (DNS)

- **O que:** novo módulo **Adblock (DNS)** na sidebar (9ª página). Bloqueia
  anúncios/rastreadores para a rede inteira via dnsmasq, gerando
  `/etc/dnsmasq.d/archserver-adblock.conf` com linhas `address=/dominio/0.0.0.0`
  (bloqueia o domínio **e** subdomínios). A página baixa listas de fontes
  http(s) (padrão: StevenBlack unified hosts + Peter Lowe) para o cache do
  usuário, aceita fontes customizadas e whitelist (um domínio por linha), e
  mostra prévia antes de aplicar. Dashboard ganhou o card "Adblock (DNS)".
- **Por quê:** pedido do usuário ("quero implementar adblock"). Decisão técnica:
  DNS-level no dnsmasq reaproveita o backend já gerenciado pelo módulo DHCP —
  nftables por IP bloqueia demais (CDNs compartilhadas) e instalar
  Pi-hole/AdGuard duplicaria painéis.
- **Segurança:** download roda como usuário comum (só grava em
  `~/.cache/archserver/adblock`); aplicação segue o fluxo normal (helper via
  pkexec + confirmação). O helper ganhou o caminho de escrita do conf adblock
  com validação de conteúdo **mais estrita** que os demais: só comentários,
  linhas em branco e `address=/dominio/0.0.0.0` (TLD precisa começar com
  letra — rejeita IP puro), limite de 32 MB/600 mil linhas. Plano forjado com
  conteúdo arbitrário → rejeitado (testado).
- **Honestidade de estado:** a página detecta e avisa (a) se
  `/etc/dnsmasq.conf` não tem `conf-dir=/etc/dnsmasq.d` ativo (sem isso o
  arquivo é ignorado — vale para DHCP também) e (b) se o DHCP distribui DNS
  externo (ex.: 1.1.1.1), caso em que o adblock não teria efeito nos clientes.
- **Validação:** 58 testes de serviço/helper (parsing hosts/AdGuard, whitelist,
  planos, regressões FASE 9, rejeições maliciosas), download real (85.918
  domínios, conf gerado passa 100% na regra do helper, dry-run rc=0 sem gravar
  nada), UI offscreen 9 páginas × 3 temas.

### Correção: "Iniciar como root" abria uma segunda janela branca

- **Erro:** o botão relançava a GUI inteira via `pkexec env ... main --as-root`.
  Como `pkexec` roda com `HOME=/root`, a 2ª instância não encontrava
  `~/.config/archserver/config.json`, o tema `system` resolvia para **light**
  no meio do tema escuro do usuário = janela branca, duplicada.
- **Correção (causa raiz):** a GUI **nunca** roda como root — o privilégio
  sempre foi do helper por ação. O botão virou **"Conceder privilégio
  (pkexec)"**: chama `pkexec helper --probe` (no-op estrito: não lê stdin, não
  executa nada) na mesma janela e a autorização `auth_admin_keep` é reutilizada
  nas ações seguintes. Estados pendente/concedido/negado com polling em
  background; sem segunda janela, sem herdar `HOME` errado.
- **Validação:** probe rc=0 com stdin vazio e sujo; fluxo simulado
  pendente→concedido→negado (rc 126) com UI correta; plano malicioso continua
  rejeitado (rc 2).

### Refinamento visual (FASE 12)

- Tokens de cor/tema centralizados em `src/archserver/ui/theme.py`
  (LIGHT/DARK + QSS global); removidas 46 cores hex fixas que quebravam o tema
  escuro (fundo `#f5f7fb` hardcoded no `QStackedWidget` era a causa raiz do
  "tudo claro com texto branco invisível"). Ícones padronizados em
  `ui/icons.py` (tema do sistema com fallback desenhado próprio). Status/títulos
  padronizados por objectName (`cardTitle`, `muted`, `output`).

### Empacotamento (FASE 10) e endurecimento (FASE 9)

- Layout de instalação (`/usr/bin/archserver`,
  `/usr/lib/archserver/archserver-root-helper.py`, política polkit
  `org.archserver.manage`, PKGBUILD, `.desktop` genérico), helper com caminho
  fixo e rejeição de caminhos arbitrários (`PrivilegeError`).
- Helper endurecido: allowlists de escrita/comandos, validação `nmcli` por
  chave, redação de `command_inputs` nos logs, `--probe`.

## 2026-12-31 (início)

### Scaffold inicial (FASE 1–8)

- Projeto criado: Python + PySide6 (Qt6), módulos DHCP (dnsmasq), Samba,
  Firewall (nftables), Rede, Diagnóstico, Configurações e Ajuda, com modelo de
  plano de ação (prévia → confirmação → privilégio → aplicação → backup/restore),
  tema claro/escuro/sistema e detecção de privilégio. Repositório privado
  `willianholtz/ArchServer` com README.
