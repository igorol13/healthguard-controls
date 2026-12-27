# Midea HealthGuard — controles locais para Home Assistant

**Versão inicial 0.2.2.** Instalada e validada em uma unidade real com Home Assistant. A compatibilidade é restrita ao modelo, subtipo e versão da biblioteca indicados abaixo. Não é uma integração oficial da Midea nem um substituto da integração Midea existente.

## Compatibilidade

- Lava e seca Midea HealthGuard comercializada no Brasil, tipo `0xDB` (219), modelo `38132381`, subtipo `16944`, protocolo LAN V3.
- Baseline de desenvolvimento: Home Assistant Core 2026.12.3, biblioteca `midea-local==15.5.0`. A extensão desabilita os controles quando a versão da biblioteca diverge dessa versão, até que a compatibilidade seja validada.
- Uma integração Midea nativa já configurada e funcionando é necessária. Não há nova conta, nova coleta de credenciais nem conexão LAN permanente paralela.
- Não pressupõe compatibilidade com outros modelos, subtipos ou versões da biblioteca. Se não houver confirmação de compatibilidade, os controles adicionais devem permanecer indisponíveis.

## Escopo da revisão

- Seletores de programa, temperatura, centrifugação e secagem; opções disponíveis somente de acordo com o programa selecionado.
- Enxágue extra, turbo, pré-lavagem, tira manchas e vapor, quando permitidos pelo programa.
- Selecionar um programa pode restaurar os próprios padrões da lavadora. A leitura deve confirmar isso antes de novos ajustes.
- Nas opções da integração no Home Assistant, escolha o limite máximo de secagem manual: 30, 60, 90, 120 (padrão) ou 180 minutos. Aumentar para 180 exige alteração explícita da opção. O limite não altera as opções físicas nem cria durações que o programa não oferece. Automático não é afetado e pode durar mais que o limite configurado. Desodorizar tem durações próprias e não recebe esse limite.
- Perfis personalizados locais, com nome livre (por exemplo, **Roupa de cama**). Captura de configuração mesmo durante o ciclo, desde que o reporte seja válido e atual; aplicação posterior do programa e seus parâmetros, sem iniciar nem programar lavagem. Preserva o Favorito interno do aparelho.
- Iniciar, pausar e continuar são botões explícitos e separados, com guardas de estado e confirmação. A integração Midea nativa permanece disponível. Trocar programa ou aplicar perfil não inicia o ciclo. Em Sintéticos, foram efetivamente testados o início, a pausa e a retomada. O comando antigo de início/retomada não preservava extras; a forma completa confirmou a programação. A pausa nativa pode reduzir temporariamente um enxágue, restaurado na retomada completa com base na configuração anterior.

**Fora do escopo validado:** comando remoto de “Adiar fim” (o teste do painel armou um agendamento de verdade, posteriormente cancelado), gravação do Favorito interno, outras variantes de hardware, instalação automática, início não supervisionado e qualquer bypass das proteções do aparelho.

## Mapeamento do modelo

14 programas foram selecionados remotamente e confirmados por resposta do aparelho em espera. Foram feitas **230 verificações individuais de parâmetros**, com confirmação de resposta, mais 16 confirmações em 17 testes direcionados de secagem e da interação secagem/centrifugação do Rápido. O primeiro teste de Automático no Rápido detectou a mudança de rotação e foi repetido após reconhecer a alteração natural do firmware. Em todos esses testes a máquina permaneceu em espera. Isso **não** significa testar todas as combinações possíveis de parâmetros ou executar ciclos reais.

| Programa / código | Temperatura no painel | Centrifugação no painel | Secagem / demais opções |
|---|---|---|---|
| Algodão — 00 | fria, 20, 30, 40, 50, 60 °C | nenhuma ou 400–1400 rpm | Desligada/Automático/30/60/90/120/180 min; enxágue extra, turbo, pré-lavagem, tira manchas, vapor. |
| Mix — 03 | fria, 20, 30, 40, 50, 60 °C | nenhuma ou 400–1400 rpm | Mesmas opções do Algodão. |
| Sintéticos — 04 | fria, 20, 30, 40 °C | nenhuma ou 400–1200 rpm | Desligada/Automático/30/60/90/120/180 min; enxágue extra, turbo, pré-lavagem. |
| Esterilizar — 70 | 70 °C fixos | até 1400 rpm | Somente enxágue extra. |
| Centrifugar — 09 | — | 400–1400 rpm | Sem parâmetros de lavagem/secagem. |
| Secar — 16 | — | nenhuma ou até 1400 rpm | Automático ou 30/60/90/120/180 min; limite manual do HA configurável. |
| Rápido — 02 | fria, 20, 30 °C | nenhuma, 400, 600, 800 rpm (em secagem automática, o aparelho pode reajustar para 1200 rpm; a interface deve refletir esse reporte) | Secagem desligada/automática, enxágue extra. |
| Desodorizar — 15 | — | — | 10, 20, 30, 40 min. Código específico do programa. |
| Super Eco — 01 | fria, 20, 30, 40, 50, 60 °C | até 1400 rpm | Enxágue extra, turbo; sem secagem. |
| Delicado — 05 | fria, 20, 30, 40 °C | nenhuma, 400, 600, 800 rpm | Enxágue extra; sem secagem. |
| Pesado — 73 | fria, 20, 30, 40, 50, 60 °C | nenhuma, 400, 600, 800, 1000, 1200, 1400 rpm | Desligada/Automático/30/60/90/120/180 min no painel; limite do HA configurável; todas as cinco funções adicionais. |
| Edredom — 0F | fria, 20, 30, 40 °C | nenhuma, 400, 600, 800 rpm | Enxágue extra; sem secagem. |
| Limpeza do tambor — 77 | 60 °C fixos | — | Nenhum parâmetro ajustável. |
| Favorito — FE | fria, 20, 30, 40, 50, 60 °C | nenhuma, 400, 600, 800, 1000, 1200, 1400 rpm | Igual ao conjunto amplo do Pesado; recupera configuração salva no aparelho, sem sobrescrevê-la automaticamente. |

Códigos em hexadecimal. A opção sem centrifugação deve ser oferecida apenas em programas que a aceitam; não se deve forçar zero num programa que exige rotação. Não há opção de 150 minutos no painel deste aparelho.

### Evidência de validação

- **Reporte do aparelho e painel físico:** seleção de Algodão → Sintéticos, secagem de 90 → 60 min no Favorito, sem secagem → 30 min, 30 → 60 min em Sintéticos, centrifugação 800 → 1000 rpm e temperatura 30 → 20 °C em Sintéticos. Em todas essas mudanças a lavadora permaneceu em espera; o painel confirmou os parâmetros solicitados.
- **Reporte e painel:** ativação individual de pré-lavagem, enxágue extra e turbo em Sintéticos. Foram observadas alterações esperadas no tempo estimado.
- **Reporte sem nova inspeção física:** varredura dos 14 programas, 230 verificações individuais de parâmetros e testes direcionados adicionais. Sintéticos aceita também Automático, 120 e 180 min; Algodão, Mix e Secar aceitam 180 min. Desodorizar: códigos 3, 1, 2, 4 produzem respectivamente 10, 20, 30, 40 min de tempo total; não confundir com a tabela de secagem comum. Tira manchas (máscara 0x08) e vapor (0x10) aceitos pelo aparelho; o vapor pode reajustar automaticamente o nível de água.
- **Interação Rápido:** ao habilitar secagem Automático, o firmware alterou a centrifugação para 1200 rpm; em seguida foi possível retornar a 800 rpm sem desligar a secagem e desligá-la restaurou a rotação padrão de 800 rpm. Com Automático ligado, 0/400/600/800 rpm foram aceitos; selecionar diretamente 1200 rpm foi ignorado pelo aparelho, portanto o valor é mostrado apenas quando resulta do ajuste automático. O controle deve refletir a resposta do aparelho e a aplicação de um perfil precisa definir a secagem antes da centrifugação nesse programa.
- **Não validado:** todas as permutações de temperatura/centrifugação/secagem/funções em todos os programas; comandos de adiamento; teste físico de início/pausa/continuação decorrente desta revisão; outros modelos.
- **Testes offline da revisão local:** 39 testes locais passaram, incluindo confirmação atrasada sem novo envio. Os testes públicos usam somente dados sintéticos: 23/23 testes passaram no staging 0.2.2. A revisão 0.2.2 foi carregada pelo Home Assistant e o teste real de salvar, trocar de programa e reaplicar um perfil confirmou sete parâmetros, restaurando o estado original e excluindo apenas o perfil temporário. O formulário da integração confirmou as opções 30/60/90/120/180 minutos, padrão 120. Um segundo perfil temporário permaneceu disponível após recarga da extensão, sem reiniciar o Core. Foram testados comandos físicos de início/pausa/continuação em Sintéticos, mas a revisão permanente ainda precisa de uma homologação completa em ciclo vazio. A edição intencional de opções durante a pausa e outras etapas/programas não foi validada.

## Segurança e comportamento esperado

1. Ajustes requerem aparelho ligado, em espera, controle remoto habilitado, reporte atual e formato conhecido; comandos recusados se o ciclo estiver em execução, pausado ou agendado.
2. Uma única mudança por vez, conferindo estado recebido; se houver falha, desconexão ou resposta inesperada, parar sem repetição automática ou início.
3. Mudanças de parâmetros não enviam comandos de energia nem de execução. Campos não selecionados devem ser preservados; alterações calculadas pelo firmware devem ser distinguidas de configurações não solicitadas.
4. Aplicar perfil não significa iniciar. Se a aplicação falhar a meio, pode ficar parcialmente aplicada; não há rollback automático cego. A interface deve informar a falha.
5. Perfis não incluem agendamento, estado de execução, token, chave, serial do aparelho ou frames brutos. Eles são armazenados localmente pelo HA, com nomes escolhidos pelo usuário. A leitura da configuração durante lavagem não implica permissão para escrever em funcionamento.
6. As proteções próprias da lavadora não são contornadas. Em caso de atualização incompatível do HA ou da biblioteca, remover/desabilitar a extensão adicional não deve afetar a integração nativa.

## Instalação, atualização e remoção

A extensão encontra-se em `custom_components/healthguard_controls`. Antes de instalar, fazer backup da configuração do HA, verificar a versão requerida da biblioteca nativa e copiar apenas essa pasta para a pasta `custom_components` do HA. Reiniciar o Core, adicionar a integração HealthGuard Controls em Configurações → Dispositivos e serviços → Adicionar integração (se ainda não cadastrada) e confirmar o estado dos seletores. O limite da secagem é alterado em Configurações → Dispositivos e serviços → HealthGuard Controls → Configurar. Confirme a compatibilidade antes de instalar; não sobrescrever o componente nativo `midea`. A remoção da extensão não deve desconfigurar a integração Midea nativa; backup dos perfis é recomendado antes de remover.

## Desenvolvimento e contribuição

A solução atual depende de detalhes de implementação da biblioteca nativa. API pública com suporte a este modelo na biblioteca [midea-local](https://github.com/midea-lan/midea-local) é a forma preferida de reduzir acoplamento. Também seria necessária contribuição posterior a [Home Assistant Core](https://github.com/home-assistant/core/tree/dev/homeassistant/components/midea) para oferecer entidades programáveis nativas; os perfis personalizados podem continuar como funcionalidade local separada.

Testes offline públicos (Python, `midea-local==15.5.0` instalado, sem dispositivo): execute `python -m unittest discover -s tests -v` na raiz do repositório.

Privacidade: não anexar capturas particulares, diagnósticos integrais do HA, scripts de conexão ou dados pessoais ao repositório. Reproduzir somente campos mínimos do protocolo em mensagens artificiais para os testes.




### Regressão de início, pausa e retomada (0.2.2)
Em uma lavagem real autorizada em Sintéticos, o início completo preservou a temperatura de 40 °C, 1000 rpm, sem secagem, pré-lavagem, turbo e enxágue extra. O comando curto de pausa reduziu os enxágues de três para dois. O comando completo de retomada recuperou três enxágues sem alterar os outros ajustes. A versão 0.2.2 usa parâmetros completos no início e na retomada, retém em memória o estado anterior às pausas feitas pela própria extensão e restaura somente a perda de enxágue comprovada, recusando outras divergências. Não modifica configurações no meio do ciclo por seleção comum, nem retoma de forma automática. A alteração intencional de parâmetros após o início permanece uma pesquisa futura em ciclo vazio.


## Licença e atribuição

Distribuído sob MIT, com preservação do aviso de copyright da biblioteca upstream [midea-local](https://github.com/midea-lan/midea-local). O componente adicional é um projeto independente, não oficial; não distribui código Lua de fornecedor, logs ou capturas reais.
