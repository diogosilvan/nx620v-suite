Suíte 100% embarcada em Go no TP-Link NX620v — controle completo de 5G/4G, 464XLAT/CLAT nativo, Beamforming 5G NR, Telefone (VoLTE/VoWiFi), Wi-Fi 6 160 MHz (E0), WireGuard VPN (Servidor, Cliente multi-perfil e Cloudflare WARP), DDNS dinâmico, bot do Telegram, cooler, eSIM, Speedtest, Mapa Anatel, Starlink D2D, telemetria de hardware e Boot Automático.

## Novidades da v2.2.1

- **Correção definitiva de queda de internet no Cloudflare WARP / WireGuard Cliente:** detecta automaticamente a ausência de NAT66 no kernel do NX620v para nunca criar `ip -6 rule` em blackhole (mantendo IPv6 nativo, DNS do roteador, DuckDNS e CLAT intactos em perfis dual-stack), ativa **Auto-Fallback (`require_tunnel_internet`) por padrão** em novos perfis e pareamentos WARP, e adiciona re-resolução IPv4/IPv6 + rebind automático de endpoint após trocas de interface `ccmni*`.
- **CLAT resiliente a handover de PDN (`clat0`):** identifica a interface `ccmni*` realmente ativa com IPv6 global e remove rotas padrão IPv6 obsoletas (`metric 256`) durante transições da operadora.
- **Novo Mapa Anatel vetorial (Web & Android — PR #10 por `@amorim`):** migração para **MapLibre GL JS v6** (Web) e **MapLibre Native** (Android) com mapas vetoriais claro/escuro, satélite e OSM, visualização de sites **SEI** pendentes/upgrade, setores em foco, busca unificada (cidade, `#station_id` e SEI) e cartão flutuante animado.
- **Anatel 100% no cliente (zero peso na CPU e flash do NX620v):** descompressão XZ, decodificação `ANATEL1`/`SEIX1`, banco local (**IndexedDB** na Web e **SQLite** no Android) e estimativa de torre servidora agora rodam integralmente no navegador/app Android.
- **Timing Advance (TA) 5G NR / 4G LTE ao vivo no Mapa:** leitura direta dos registros/eventos ICD do MediaTek T750 via `DiagHub` com anel de distância em tempo real (ajustado por SCS), ação rápida para capturar RACH TA e gestão automática da captura ao entrar/sair do mapa.

## Instalação rápida

- **PC (Windows / macOS / Linux):** baixe `NX620v-Suite-*` abaixo e execute conectado à rede do NX620v.
- **Android:** baixe `nx620v-suite-v2.2.1-release.apk` e toque em **Acordar pela LAN**.
- **Uso diário:** acesse `http://192.168.1.1:8620` no navegador *(com Boot Automático ativo, os apps deixam de ser necessários após a 1ª instalação)*.

> **Aviso:** software experimental, uso por sua conta e risco (GNU GPL-3.0). Não exponha a porta `8620` à internet. Base derivada de [`diogosilvan/nx620v-suite`](https://github.com/diogosilvan/nx620v-suite).
