Suíte 100% embarcada em Go no TP-Link NX620v — controle completo de 5G/4G, 464XLAT/CLAT nativo, Beamforming 5G NR, Telefone (VoLTE/VoWiFi), Wi-Fi 6 160 MHz (E0), WireGuard VPN (Servidor, Cliente multi-perfil e Cloudflare WARP), DDNS dinâmico, bot do Telegram, cooler, eSIM, Speedtest, Mapa Anatel, Starlink D2D, telemetria de hardware e Boot Automático.

## Novidades da v2.2.2

- **Correção de gestos no Mapa Anatel (Android):** desativa o gesto lateral do menu enquanto o mapa está aberto e bloqueia a interceptação de toques no `MapView`, permitindo arrastar e dar zoom livremente sem puxar a barra lateral.
- **UL CA 4G LTE na interface:** corrige a detecção em `AT+EDMFAPP=6,4` para reconhecer `LTE SCC` com UL configurado (`ul_state = 1`) quando ativada sob carga (`dl_state = 2` / transmissão UL ativa), acendendo a tag `UL CA` e o combo de bandas no 4G sem falsos positivos em idle.
- **Potência TX separada por canal em 5G, 4G e 3G:** leitura nativa de **PUSCH TX** e **PUCCH TX** diretamente do `AT+EDMFAPP=6,4` em 5G NR e 4G LTE (0% CPU extra, mesmo sem `DiagHub`), além de decodificação ICD L1 para 4G LTE (`0x7014` / `0x7012` + Path Loss) e EM `0x13` para 3G WCDMA (**UE TX** / **DPCCH**), com rótulos adaptados na Web e no Android.
- **Atualização via GitHub resistente a HTTP 403 (WARP / CGNAT):** fallback automático via redirect web (`/releases/latest`) no app Android e no `nx-router` sempre que `api.github.com` atingir rate limit (`403`/`429`), mantendo verificação completa de SHA-256 e assinatura.

## Instalação rápida

- **PC (Windows / macOS / Linux):** baixe `NX620v-Suite-*` abaixo e execute conectado à rede do NX620v.
- **Android:** baixe `nx620v-suite-v2.2.2-release.apk` e toque em **Acordar pela LAN**.
- **Uso diário:** acesse `http://192.168.1.1:8620` no navegador *(com Boot Automático ativo, os apps deixam de ser necessários após a 1ª instalação)*.

> **Aviso:** software experimental, uso por sua conta e risco (GNU GPL-3.0). Não exponha a porta `8620` à internet. Base derivada de [`diogosilvan/nx620v-suite`](https://github.com/diogosilvan/nx620v-suite).
