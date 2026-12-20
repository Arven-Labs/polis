# 0043: Aviso do servidor caído: batimento de saída para um serviço externo (Healthchecks.io)

**Data:** 2026-12-20
**Estado:** proposto. O dono decidiu em 2026-12-20 "só o ADR agora": registra-se a escolha, sem código. A adoção do Healthchecks e o PR do ping ficam para quando houver produção ou ele pedir.

## Contexto
O alerta ativo (runbook, "Alerta ativo") e o aviso do backup parado (ADR 0025, Atualização) rodam dentro do `agendador`. Servidor, Docker ou agendador parados os silenciam, e uma coleta pendurada também (o aviso roda depois da coleta, na mesma volta). Nada de dentro da máquina cobre isso (P-29). Falta um serviço **fora** que alerte pela ausência de um sinal (*dead man's switch*).

Fatos lidos no código e na doc, em 2026-12-20:
- `scripts/agendador.sh` já grava um batimento a cada volta e a cada 30 s enquanto o comando roda (`AGENDADOR_PULSO`), e o pulso para depois de `AGENDADOR_TETO` (1800 s). Um ping amarrado a esse batimento cobre também a coleta pendurada.
- A produção ainda não existe: provedor, domínio e HSTS estão em "Não existe ainda" do runbook. O dono disse (2026-12-20) que a produção fica **na VM do PC dele por um tempo**; o VPS do ADR 0011 vem depois.
- O Dockerfile do app não tem `curl` nem `wget` (`grep` vazio): o ping teria de sair pelo Python ou a imagem ganharia uma ferramenta.

## Decisão (proposta)
1. **Batimento de saída:** o `agendador` faz uma requisição HTTPS a uma URL secreta de um serviço *dead man's switch* a cada volta saudável. Sem ping dentro da janela, o serviço avisa o dono pelos canais dele. O aviso **não** passa pelo nosso `ALERT_WEBHOOK_URL`, porque ele morre junto com o agendador.
2. **Serviço: Healthchecks.io hospedado**, plano gratuito (BSD-3, ativo, release v5.1 de 2026-12-14). Auto-hospedar só faz sentido com uma segunda máquina fora da primeira.
3. **Atrás de uma função nossa de ping** (uma variável `HEARTBEAT_PING_URL`, vazia = desligado, https obrigatório, valor nunca em log, como a do webhook). Trocar de serviço custa uma variável.
4. **O ping só sai se a volta foi saudável** (comando terminou dentro do teto). Coleta pendurada para o ping e o serviço avisa.
5. **Código fica para depois:** este ADR só registra a escolha. A implementação é um PR próprio, quando a produção existir ou o dono pedir, e passa pelos portões de CI/infra (§4).

## Alternativas
- **Uptime Kuma auto-hospedado (MIT, 2.5.13):** descartado como único vigia; rodaria na mesma máquina que ele vigia, e não cobre a máquina cair.
- **Sonda de URL de terceiros (UptimeRobot e similares):** descartada por ora; exige site público (ainda não há domínio) e não vê agendador parado nem coleta pendurada. Pode entrar depois como complemento.
- **Código próprio:** sem uma segunda máquina para vigiar a primeira, não resolve.

## Consequências
- Cobre servidor, Docker, agendador parados e coleta pendurada, com a produção atrás do PC (o ping é de saída; não precisa de IP público).
- **Na VM do PC, PC desligado ou VM pausada dispara o aviso**: é um falso positivo esperado. Se o dono não quiser isso, a janela do serviço é ajustada ou o aviso silenciado enquanto a produção for temporária.
- O sinal de vida (só "estou vivo", sem dado de usuário) sai para um terceiro, e a URL do ping é segredo.
- Dependência de um serviço hospedado: se ele cair, o aviso não chega (e nada nos diz isso). Limite aceito.

## Não medido (conferir antes de adotar)
Página oficial de preços e canais de aviso do plano gratuito (só fontes de terceiros citam 20 jobs); comportamento do ping contra o serviço real; política de dados; tamanho da janela ideal (a volta é de 1 min, a coleta passa de 3 min).
