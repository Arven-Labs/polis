# 0043: Aviso do servidor caído: batimento de saída para um serviço externo (Healthchecks.io)

**Data:** 2026-12-20
**Estado:** aceito em 2026-12-20, implementado no PR do ping (`heartbeat.py`, `HEARTBEAT_PING_URL`). O dono pediu o código na mesma sessão (depois de decidir "só o ADR" para o #1399) e escolheu: ping no fim do `collect_due`; pingar mesmo com coleta ou normalização recusada; URL inválida só desliga o ping; texto "ping externo: desligado (sem HEARTBEAT_PING_URL)". **Nunca exercido contra o Healthchecks real nem numa produção.**

## Contexto
O alerta ativo (runbook, "Alerta ativo") e o aviso do backup parado (ADR 0025, Atualização) rodam dentro do `agendador`. Servidor, Docker ou agendador parados os silenciam, e uma coleta pendurada também (o aviso roda depois da coleta, na mesma volta). Nada de dentro da máquina cobre isso (P-29). Falta um serviço **fora** que alerte pela ausência de um sinal (*dead man's switch*).

Fatos lidos no código e na doc, em 2026-12-20:
- `scripts/agendador.sh` já grava um batimento a cada volta e a cada 30 s enquanto o comando roda (`AGENDADOR_PULSO`), e o pulso para depois de `AGENDADOR_TETO` (1800 s). (A ideia inicial era amarrar o ping a esse batimento; a decisão 4 a substituiu por um ping só no fim da volta, que também cobre a coleta pendurada.)
- A produção ainda não existe: provedor, domínio e HSTS estão em "Não existe ainda" do runbook. O dono disse (2026-12-20) que a produção fica **na VM do PC dele por um tempo**; o VPS do ADR 0011 vem depois.
- O Dockerfile do app não tem `curl` nem `wget` (`grep` vazio): o ping teria de sair pelo Python ou a imagem ganharia uma ferramenta.

## Decisão
1. **Batimento de saída:** o `agendador` faz uma requisição HTTPS a uma URL secreta de um serviço *dead man's switch* ao fim de cada volta do `collect_due` (ver a decisão 4 para quando ele sai e quando não). Sem ping dentro da janela, o serviço avisa o dono pelos canais dele. O aviso **não** passa pelo nosso `ALERT_WEBHOOK_URL`, porque ele morre junto com o agendador.
2. **Serviço: Healthchecks.io hospedado**, plano gratuito (BSD-3, ativo, release v5.1 de 2026-12-14). Auto-hospedar só faz sentido com uma segunda máquina fora da primeira.
3. **Atrás de uma função nossa de ping** (uma variável `HEARTBEAT_PING_URL`, vazia = desligado, https obrigatório, valor nunca em log, como a do webhook). Trocar de serviço custa uma variável.
4. **O ping sai no fim de cada `collect_due`, depois dos alertas** (reescrita de 2026-12-20; a versão de antes dizia "só se a volta foi saudável"). Sai também quando uma coleta ou normalização é recusada (`CommandError`): o ping diz "o agendador terminou a volta", e a recusa já tem o alerta das fontes. Não sai se `scheduling.collect_due` levantar (banco fora) nem com coleta pendurada: o serviço avisa. Sem o pulso do `agendador.sh`: um ping só no fim. **Limite:** sem `ALERT_WEBHOOK_URL`, ou com o webhook fora do ar em toda volta, uma normalização recusada fica com o painel externo verde.
5. **Variável própria `HEARTBEAT_PING_URL`, só no `agendador`.** URL inválida (http, porta não numérica, espaço, caractere de controle) **não** impede o Django de subir: só o ping é desligado e o log diz `ping externo: URL inválida` a cada volta, porque derrubar a coleta por um erro de digitação deixaria o agendador `healthy` com a coleta parada. O formato é conferido antes de conectar (só ASCII, https, sem espaço, controle, porta inválida, nem `@`, `\` ou `%` no host), para o log dizer `URL inválida` e não `falha de rede`. **Os dois protegem a URL de vazar numa mensagem de erro:** o `except` que não guarda a exceção cobre o que acontece dentro do `try`, e o pré-check cobre o `urllib.request.Request(...)`, que fica fora do `try` e, numa URL sem esquema, levanta um `ValueError` com a URL inteira (sondado na revisão da Sessão 271). Quem afrouxar o pré-check abre esse caso. O pré-check também evita mandar ao DNS um trecho da URL com `@` ou `\` no host, mas **não evita tudo**: outros símbolos no host e um `.` no lugar da `/` (`hc-ping.com.<uuid>`) passam e iriam ao resolvedor (limite aceito; o passo 3 do runbook denuncia o erro).
6. **Tempo limite de 5 s POR OPERAÇÃO do socket, não para o ping inteiro** (decisão do dono, 2026-12-20: só documentar, sem prazo total). O caso comum fica abaixo dos 8 s do `trap` do agendador; DNS, vários endereços ou um serviço que responde aos poucos passam disso (medido: 1 byte a cada 0,4 s com `timeout` de 1 s levou 14,8 s e terminou em sucesso). O ping é sequencial dentro do `collect_due`, então um serviço lento atrasa a volta seguinte; um ping travado deixa de chegar e o serviço externo avisa, e passado o teto de 1800 s do pulso, mais os 3 minutos do healthcheck, o agendador fica `unhealthy` (pouco mais de 30 minutos).

## Alternativas
- **Uptime Kuma auto-hospedado (MIT, 2.5.13):** descartado como único vigia; rodaria na mesma máquina que ele vigia, e não cobre a máquina cair.
- **Sonda de URL de terceiros (UptimeRobot e similares):** descartada por ora; exige site público (ainda não há domínio) e não vê agendador parado nem coleta pendurada. Pode entrar depois como complemento.
- **Código próprio:** sem uma segunda máquina para vigiar a primeira, não resolve.

## Consequências
- Cobre servidor, Docker, agendador parados e coleta pendurada, com a produção atrás do PC (o ping é de saída; não precisa de IP público).
- **Na VM do PC, PC desligado ou VM pausada dispara o aviso**: é um falso positivo esperado. Se o dono não quiser isso, a janela do serviço é ajustada ou o aviso silenciado enquanto a produção for temporária.
- O sinal de vida (só "estou vivo", sem dado de usuário) sai para um terceiro, e a URL do ping é segredo. **O IP de quem hospeda a produção chega ao serviço** (na VM do PC, o IP da casa do dono). Use a URL por UUID, não a de chave do projeto (vale para todos os checks).
- **UUID inexistente responde `200 OK (not found)`** (doc oficial lida em 2026-12-20): o polis vê sucesso e nada avisa. O runbook manda conferir no painel que o check recebeu o 1º ping, **também a cada troca de URL**. O código não lê o corpo da resposta (decisão do dono, 2026-12-20: não medi o texto exato que o serviço devolve, e um aviso falso a cada volta seria pior que o silêncio).
- O ping é um GET em `apps/sources/heartbeat.py`, com o mesmo opener do webhook (sem redirecionamento, sem proxy, https por padrão).
- Dependência de um serviço hospedado: se ele cair, o aviso não chega (e nada nos diz isso). Limite aceito.

## Não medido (conferir antes de adotar)
Canais de aviso do plano gratuito (a doc oficial lida em 2026-12-20 não os lista; a página de preços diz 20 jobs); mínimo, máximo e padrão de período e tolerância; se um check que nunca recebeu ping avisa; comportamento do ping contra o serviço real; política de dados; tamanho da janela ideal (a volta é de 1 min, a coleta passa de 3 min).
