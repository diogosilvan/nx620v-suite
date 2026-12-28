# nx-router

Painel do NX620v em um binário único, para rodar **dentro do roteador**, sem PC e sem SSH.
A página é a mesma do projeto (`web/static`), embutida no programa.

**Estado:** testado só para leitura no NX620v, firmware 1.3.0: visão geral, eSIM, rádio, SIM, Wi-Fi, hardware e terminal.
Usa cerca de 14 MB de RAM. Os ajustes, o download de eSIM, a API da TP-Link e a partida logo após reiniciar o roteador só foram testados em simulação.

| Funciona | Fica no painel do PC |
|---|---|
| Visão geral, console AT, eSIM (ler, ativar, renomear, apagar, avisos, baixar perfil), rádio, predefinições, SIM, SMS, Wi-Fi e 160 MHz, ventoinha, hardware, privacidade, logs, terminal, Starlink, gravação, aviso após reiniciar | Speedtest, NetLoad, Anatel, calibração E0 de 160 MHz |

## Compilar (Go 1.27 ou mais novo)

Dentro de `nx-router`:

```sh
go run ./tools/pack
CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build -trimpath -ldflags="-s -w" -o dist/nx-router .
go test .
```

A única dependência direta em Go é a [euicc-go](https://github.com/damonto/euicc-go), usada para baixar perfis de eSIM.

## Usar no roteador

```sh
/data/nx-router/nx-router set-pin    # uma vez; mínimo de 6 caracteres
/data/nx-router/nx-router set-pass   # senha de administrador; também dá para usar Config. na página
/data/nx-router/nx-router start      # é este comando que o ESP32 vai chamar
/data/nx-router/nx-router status
/data/nx-router/nx-router stop
```

- `start` se solta da sessão SSH, espera o painel abrir e só então termina. Se já estiver rodando, não faz nada.
- O código de saída é 0 em caso de sucesso e 1 em caso de erro.
- A porta padrão é a 8620, aberta só na rede local (IPv4 da `br0`) e em `127.0.0.1`.
- `config.json` fica ao lado do programa e guarda o PIN e a senha de administrador em texto, com permissão 0600.
- O registro fica em `/tmp/nx-router.log`, na RAM, com até 256 KB.
- Sem página aberta, o painel não consulta o modem, exceto com gravação, Starlink, ventoinha ou guarda de 160 MHz ligados.
- A senha de administrador é usada na API da TP-Link: nome e rádio do Wi-Fi, trava 5G, WAN, privacidade e TR-181.
- As gravações ficam em `/tmp` (até 10, com 8 MB cada) e somem ao reiniciar o roteador. Exporte antes.
- Ao parar, ou se o painel cair, o controle da ventoinha volta ao firmware.
- Não use dois painéis no mesmo roteador ao mesmo tempo.

O PIN dá acesso ao console AT como root e trafega sem criptografia (HTTP). Não exponha a porta à internet.

## Baixar perfil de eSIM

- Não usa o `lpac`. O protocolo é da `euicc-go`; o painel leva os comandos ao chip por `AT+CGLA`, em blocos de 100 bytes.
- O roteador precisa de internet por um perfil ativo. Se a operadora em uso só entrega IPv6, um servidor que só tem IPv4 fica inacessível.
- O certificado do servidor é conferido pelas autoridades de eSIM (GSMA). Se não for reconhecido, o painel segue e registra: no download, quem autentica o servidor é o chip; nos avisos, ninguém confere.
- O IMEI só é enviado se a opção for marcada. O código de ativação não vai para o registro.
- Se a resposta final se perder, nada é reenviado: a lista de perfis do chip decide o resultado.
- Não pare o painel nem desligue o roteador durante a instalação.

## Paridade com o backend Python

`tools/gen_from_python.py` gera as tabelas e os comandos de leitura a partir de `web/backend`.
`tools/gen_golden.py` gera 600 respostas simuladas e a saída do Python para elas; o teste em Go exige o mesmo resultado.
`tools/gen_parity.py` grava os comandos que o Python envia em cada função; o Go precisa enviar os mesmos, na mesma ordem.
Rode os três quando o backend original mudar.

## Ver a página sem roteador

```sh
NX_SIM_ADDR=127.0.0.1:8622 go test -run Demonstracao -timeout 0 .
```

Troque `NX_SIM_ADDR` por `NX_FULL_ADDR` para ver todas as abas com respostas gravadas,
ou por `NX_ESIM_ADDR` para baixar um perfil com chip e operadora simulados.
O PIN da simulação é `pin-de-teste`.

## Acompanhar o projeto original

O branch `main` é uma cópia do original; o porte fica no branch `nx-router`.

```sh
git fetch origin                  # origin = londresarthur/nx620v-suite
git switch main && git merge --ff-only origin/main && git push fork main
git switch nx-router && git merge main
```

Depois, em `nx-router`: rode os três geradores da seção de paridade, `go run ./tools/pack` e `go test .`.
Os testes apontam rotas que faltam e comandos que mudaram; funções novas na página precisam ser portadas à mão.
Se o original mudou de versão, atualize `version` em `server.go`.

As versões publicadas usam a tag `nx-router-vX.Y.Z-N`: `X.Y.Z` é a versão do original e `N`, a do porte.

## Licença

O `nx-router` é um porte do backend do [nx620v-suite](https://github.com/londresarthur/nx620v-suite) e segue a mesma licença, **GNU GPL 3.0** ([LICENSE](LICENSE)).
Os componentes de terceiros e suas licenças estão em [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt).

Ao distribuir o binário, inclua os dois arquivos e ofereça o código-fonte da mesma versão, por exemplo com um link para o commit.
Se mudar a página ou as dependências, rode `python tools/gen_licenses.py` (precisa de `npm ci` em `web/frontend`).
