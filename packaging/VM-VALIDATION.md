# Roteiro de validação — VM Arch Linux limpa (FASE 10)

> Não executar operações reais de DHCP/Samba/Firewall/Rede sem autorização específica.

## 1) Preparação
- VM Arch Linux limpa (KDE/GNOME/XFCE) com rede funcional.
- Instalar base gráfica e polkit agent do DE.
- Copiar pacote/PKGBUILD + fonte.

## 2) Build/instalação
- `makepkg -si` (ou instalar pacote gerado).
- Confirmar arquivos instalados:
  - `/usr/bin/archserver`
  - `/usr/lib/archserver/archserver-root-helper.py`
  - `/usr/share/polkit-1/actions/org.archserver.policy`
  - `/usr/share/applications/archserver.desktop`

## 3) Execução
- Abrir pelo menu do ambiente gráfico.
- Confirmar navegação das 8 páginas.
- Confirmar modo "usuário comum (somente leitura)".

## 4) Dependências/diagnóstico
- Verificar visão geral e diagnóstico (somente leitura).
- Confirmar avisos de dependências ausentes quando pacote não instalado.

## 5) Privilégio (sem aplicar config real)
- Clicar "Conceder privilégio (pkexec)".
- Confirmar que o diálogo de autenticação aparece **sem abrir uma segunda janela do app**.
- Cancelar autenticação: a janela permanece aberta, mostra aviso e o botão volta ao normal.
- Autorizar autenticação: o mesmo badge muda para "privilégio concedido" e o botão fica desabilitado.

## 6) Helper
- Confirmar que ações administrativas chamam o helper fixo.
- Confirmar que plano inválido é rejeitado (teste automatizado/manual controlado).

## 7) Remoção
- `sudo pacman -R archserver`
- Confirmar remoção dos arquivos do pacote.

## 8) Testes funcionais (somente com autorização explícita)
- DHCP/Samba/Firewall/Rede em ambiente isolado, com backup e console local.
