from __future__ import annotations

from PySide6.QtWidgets import QLabel, QTextBrowser, QVBoxLayout, QWidget

from archserver import __version__


HELP_HTML = f"""
<h2>ArchServer</h2>
<p><b>ArchServer</b> é uma GUI em Python + PySide6 (Qt6) para administrar serviços de rede no <b>Arch Linux</b> sem depender do terminal. Versão: <b>{__version__}</b>.</p>

<h3>Objetivo</h3>
<p>Facilitar a configuração de DHCP, Samba, firewall (nftables), adblock de rede e diagnóstico, com prévias claras e confirmação antes de qualquer alteração.</p>

<h3>Como funcionam prévias e confirmações</h3>
<ul>
  <li>Nenhuma alteração é aplicada automaticamente.</li>
  <li>Fluxo: configurar → validar → prévia → confirmar → pedir privilégio (quando necessário) → aplicar → validar/mostrar resultado.</li>
  <li>Quando possível, é feito backup antes de aplicar e restauração em falha.</li>
</ul>

<h3>Privilégios administrativos</h3>
<ul>
  <li><b>A GUI nunca roda como root.</b> Ela permanece como usuário comum e cada alteração é executada por um helper privilegiado (validado, com allowlist) chamado via <code>pkexec</code> no momento da ação.</li>
  <li><b>Sem privilégio:</b> ver status, interfaces, logs e gerar prévias.</li>
  <li><b>Com privilégio:</b> gravar em <code>/etc</code>, instalar pacotes e iniciar/parar/habilitar serviços — sempre com confirmação e senha de administrador.</li>
  <li>Use o botão <i>Conceder privilégio (pkexec)</i> para autorizar uma vez; as próximas ações reutilizam a autorização (a política usa <code>auth_admin_keep</code>) e nada é executado sem confirmação.</li>
</ul>

<h3>Módulos</h3>
<ul>
  <li><b>Visão geral:</b> painel com estado dos módulos, interfaces, alertas e última atualização.</li>
  <li><b>DHCP:</b> planeja/configura dnsmasq (interface, faixa, máscara, gateway, DNS, lease). Valida e mostra prévia do arquivo.</li>
  <li><b>Adblock (DNS):</b> bloqueia anúncios/rastreadores para a rede inteira via dnsmasq. Baixa listas de fontes http(s) para o seu usuário, permite whitelist e gera <code>address=/dominio/0.0.0.0</code> (domínio + subdomínios). Atenção: só funciona se os clientes usarem <b>este servidor</b> como DNS e se o dnsmasq ler <code>/etc/dnsmasq.d</code> (<code>conf-dir</code>) — a GUI avisa quando isso não está verdadeiro.</li>
  <li><b>Samba:</b> gerencia compartilhamentos (bloco gerenciado no smb.conf), usuários Samba e veto de arquivos. Valida com testparm.</li>
  <li><b>Firewall (nftables):</b> gerencia tabela própria do ArchServer (sem flush ruleset), perfis e regras. Valida com <code>nft -c</code>.</li>
  <li><b>Rede:</b> diagnóstico de interfaces/IP/gateway/rotas/DNS e planejamento de IPv4/IPv6. Aplicação automática segura apenas quando o gerenciador é identificado (NetworkManager).</li>
  <li><b>Diagnóstico:</b> checagens de rede/serviços/dependências, testes de conectividade e exportação de relatório TXT/JSON.</li>
  <li><b>Configurações:</b> preferências locais (tema, maximizado, confirmação, pasta de exportação).</li>
</ul>

<h3>Dependências (podem variar por módulo)</h3>
<ul>
  <li>Python 3.11+, PySide6 (Qt6)</li>
  <li>iproute2 (<code>ip</code>)</li>
  <li>systemd (<code>systemctl</code>, <code>journalctl</code>)</li>
  <li>dnsmasq (DHCP/Adblock), samba (Samba), nftables (Firewall)</li>
  <li>NetworkManager/nmcli (gerenciamento de rede quando aplicável)</li>
  <li>polkit/pkexec (elevação gráfica)</li>
</ul>
<p>O app informa dependências ausentes e só oferece instalação via pacman com confirmação explícita.</p>

<h3>Solução de problemas comuns</h3>
<ul>
  <li><b>Sem diálogo de root:</b> verifique se o polkit agent está ativo (KDE/GNOME/XFCE) e se <code>pkexec</code> está instalado.</li>
  <li><b>Serviço não sobe:</b> use Diagnóstico para ver status/logs e validar configuração.</li>
  <li><b>DHCP não distribui IP:</b> confira interface, faixa/sub-rede, conflito com outro DHCP e firewall.</li>
  <li><b>Samba não acessível:</b> confira serviço ativo, usuário Samba, permissões da pasta e portas no firewall.</li>
  <li><b>Adblock sem efeito:</b> confira os avisos do módulo — clientes precisam usar este servidor como DNS e <code>/etc/dnsmasq.conf</code> precisa ter <code>conf-dir=/etc/dnsmasq.d</code> ativo.</li>
  <li><b>Perda de rede após aplicar:</b> tenha acesso local/console; alterações de rede podem derrubar conexão remota.</li>
</ul>

<h3>Limitações conhecidas</h3>
<ul>
  <li>Projeto em desenvolvimento (MVP evolutivo).</li>
  <li>Aplicação de rede automática segura focada em NetworkManager identificado; outros gerenciadores podem ficar em modo prévia/diagnóstico.</li>
  <li>Rollback de rede não é garantido automaticamente.</li>
  <li>Algumas validações dependem de ferramentas instaladas (nft, testparm, nmcli etc.).</li>
  <li>Algumas <b>leituras</b> exigem root e aparecem limitadas quando a GUI não tem privilégio: <code>nft list ruleset</code>, <code>pdbedit -L</code> e <code>journalctl</code> de unidades do sistema.</li>
</ul>

<h3>Segurança</h3>
<ul>
  <li>Sem mudanças automáticas; sem instalação automática de pacotes.</li>
  <li>Relatórios/diagnósticos não incluem senhas/tokens/chaves.</li>
  <li>Preferências locais ficam em <code>~/.config/archserver/config.json</code> (XDG).</li>
</ul>
"""


class HelpPage(QWidget):
    def __init__(self) -> None:
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 28, 28, 28)
        layout.setSpacing(14)

        title = QLabel("Ajuda / Sobre")
        title.setObjectName("pageTitle")
        hint = QLabel("Guia rápido do ArchServer.")
        hint.setObjectName("muted")

        body = QTextBrowser()
        body.setHtml(HELP_HTML)
        body.setOpenExternalLinks(True)

        layout.addWidget(title)
        layout.addWidget(hint)
        layout.addWidget(body, 1)
