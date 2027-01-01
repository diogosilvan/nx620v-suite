Suíte 100% embarcada em Go no TP-Link NX620v — controle completo de 5G/4G, 464XLAT/CLAT nativo, Beamforming 5G NR, Telefone (VoLTE/VoWiFi), Wi-Fi 6 160 MHz (E0), WireGuard VPN (Servidor, Cliente multi-perfil e Cloudflare WARP), DDNS dinâmico, bot do Telegram, cooler, eSIM, Speedtest, Mapa Anatel, Starlink D2D, telemetria de hardware e Boot Automático.

## Novidades da v2.2.3

- **Telefone unificado (componente 0.3.4):** VoLTE, VoWiFi e ramal SIP agora vêm em um único pacote (`mdd-phone`, ~5,4 MB de download / ~15 MB no roteador), sem instalação separada do VoWiFi na Web nem no Android.
- **Paridade 1:1 do Mapa Anatel no Android:** adiciona captura automática de **Timing Advance (TA)** via `diag-stream` (`Auto TA`), captura sob demanda **Obter TA** (`CFUN 4→1`), anel geodésico de distância no mapa, estimativa local de **Torres Prováveis** (`Estimar` / `Auto estimar`) e linha tracejada até a torre estimada.
- **Desempate de torres por Massive MIMO via Beamforming (Web & Android):** quando o CSI-RS 5G confirma painel `≥ 16` portas (`4x2`, `4x4`, `8x2`), estações Anatel com Massive MIMO recebem bônus na pontuação sem penalizar estações SEI/pendentes.
- **Refinamento do indicador 4G UL CA:** evita que a tag `UL CA` fique travada acesa em idle no MediaTek T750 quando a `LTE SCC` retém o último `pusch_tx_pwr` em cache (`dl_state=1, ul_prb=0`).

## Instalação rápida

- **PC (Windows / macOS / Linux):** baixe `NX620v-Suite-*` abaixo e execute conectado à rede do NX620v.
- **Android:** baixe `nx620v-suite-v2.2.3-release.apk` e toque em **Acordar pela LAN**.
- **Uso diário:** acesse `http://192.168.1.1:8620` no navegador *(com Boot Automático ativo, os apps deixam de ser necessários após a 1ª instalação)*.

> **Aviso:** software experimental, uso por sua conta e risco (GNU GPL-3.0). Não exponha a porta `8620` à internet. Base derivada de [`diogosilvan/nx620v-suite`](https://github.com/diogosilvan/nx620v-suite).
