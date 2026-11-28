# Auditoria estática — J.A.R.V.I.S. MARK LXI

**Base examinada:** `J.A.R.V.I.S(1).zip` (cópia enviada nesta conversa), em 28/11/2026.

**Escopo:** raiz, subpastas, imports Python, configuração `.env`, inicialização, módulos `_impl.py`, interface e integrações remotas. Esta auditoria não executou comandos de rede, compras, shell ou controle de dispositivos; as conclusões abaixo vêm da leitura estática do código.

## 1. Inventário da cópia

| Indicador | Resultado |
|---|---:|
| Arquivos ZIP | 1.190 entradas |
| Arquivos Python totais, incluindo backups/cache | 380 |
| Arquivos Python ativos, excluindo backups/cache/artefatos históricos | 353 |
| Python em `actions/` | 230 |
| Implementações `*_impl.py` ativas | 88 |
| Declarações no `.env` | 10 |
| Nomes únicos no `.env` | 8 |

Não foram encontrados arquivos `_impl.py` vazios entre os ativos. A contagem inclui implementações funcionais, implementações parciais e stubs verdadeiros; o sufixo `_impl.py` sozinho não significa que o arquivo esteja incompleto.

O `.env` possui duas declarações repetidas: `VMS_APP_NAME` e `ICSEE_APP_NAME`. O `.env` foi lido apenas para inventariar os nomes das variáveis. Nenhum valor foi copiado para este relatório, para o `.env.example` ou para o ZIP de patch.

## 2. Raiz e arquitetura

A pasta interna `J.A.R.V.I.S/` contém, entre outros:

- `INICIAR.bat`, `CRIAR_ATALHO.ps1`, `install_24h.ps1` e `rodar_jarvis_24h.bat`;
- `requirements.txt`, `setup.py`, `.gitignore`, `README.md` e `LICENSE`;
- `main/`, `core/`, `actions/`, `providers/`, `memory/`, `ui/`, `dashboard/`, `mcp_servers/`, `plugins/`, `config/`, `tests/` e `scripts/`;
- pastas locais de `backups/`, `cache/` e `.pytest_cache/`, que não são necessárias para uma instalação limpa.

O ponto de entrada não é `main.py` na raiz. O fluxo encontrado é:

```text
INICIAR.bat
  -> python -m main
     -> main/__main__.py
        -> main/lifecycle.py
           -> main/app.py
              -> core / providers / actions / ui / dashboard
```

A UI Qt existe em `ui/` (incluindo `ui/window.py`, `ui/app.py`, `ui/hud_canvas.py` e painéis). O painel web está em `dashboard/server.py` e usa FastAPI. `main/__main__.py` documenta que a interface é criada primeiro e solicita autenticação nela.

O `main/app.py` é um módulo grande (cerca de 151 KB na cópia analisada), e deve ser refatorado em ciclos pequenos, mantendo o fluxo de inicialização e os testes atuais.

## 3. Dependências e compatibilidade

### Problemas encontrados no `requirements.txt` anterior

1. `opencv-python` e `opencv-python-headless` estavam no mesmo arquivo. São distribuições que fornecem o mesmo módulo `cv2`; manter as duas pode causar conflitos. A versão nova mantém apenas `opencv-python`, adequada à UI e à captura de câmera.
2. Algumas bibliotecas apareciam duplicadas ou misturadas com extras grandes, dificultando instalação base em Windows.
3. Imports de módulos como `audioop`, `PyMuPDF` (`fitz`), `websocket-client` (`websocket`), `nvidia-ml-py` (`pynvml`), `python-docx` (`docx`) e outros precisam ser mapeados para o nome real da distribuição PyPI.
4. O `setup.py` mencionava `requirements-local.txt` e `requirements-heavy.txt`, mas esses arquivos não existiam na cópia. O `--local` e o `--heavy` acabavam repetindo a instalação de `requirements.txt`.
5. O `setup.py` tinha a palavra-chave `packages` duplicada na chamada de `setup()`, o que gera `SyntaxError`. A chamada de metadata também ficava depois de `raise SystemExit(main())`, tornando o caminho de empacotamento inacessível.

### Estrutura adotada no patch

- `requirements.txt`: dependências base categorizadas em IA/LLM, áudio, visão, desktop/Windows, rede/segurança, Web/API e documentos/testes.
- `requirements-local.txt`: STT/TTS e bibliotecas de processamento local opcionais.
- `requirements-heavy.txt`: RAG e processamento pesado. `torch`/`torchvision` não são fixados porque a instalação deve corresponder ao hardware/driver; `face-recognition` fica documentado como opcional e não é instalado por padrão.
- `setup.py`: flags `--local`, `--heavy`, `--browsers` e `--all` agora instalam os arquivos separados; a parte setuptools tem uma única definição de `packages` e trata comandos de empacotamento.

### Python 3.13 / 3.14

- O código importa `audioop`, removido da biblioteca padrão no Python 3.13. O `requirements.txt` inclui `audioop-lts` somente a partir de Python 3.13. Referências: [documentação Python — audioop](https://docs.python.org/3.14/library/audioop.html) e [PyPI — audioop-lts](https://pypi.org/project/audioop-lts/).
- PyQt6 publica wheels `abi3` para Windows e declara suporte a Python >=3.10 na versão consultada; isso é um bom sinal para 3.13/3.14, mas não prova a compatibilidade de todas as dependências do J.A.R.V.I.S. Referência: [PyPI — PyQt6](https://pypi.org/project/PyQt6/).
- `face-recognition` informa que Windows não é oficialmente suportado e depende de `dlib`; a instalação de `dlib` em Windows/Python 3.13 tem relatos recentes de compilação problemática. Referências: [PyPI — face-recognition](https://pypi.org/project/face-recognition/) e [issue de dlib](https://github.com/davisking/dlib/issues/3146).
- A cópia do projeto tem instalador com faixa mínima 3.11 e aviso acima de 3.13. Por isso, Python 3.12 é a escolha conservadora para validar o ambiente completo; Python 3.13 exige revisar wheels/áudio; Python 3.14 permanece **não validado como conjunto**. Não foi executada instalação completa de todas as dependências neste ambiente.

## 4. `.env` e variáveis de ambiente

O `.env` é ignorado pelo `.gitignore`, o que é correto. Na cópia recebida ele tinha 10 linhas de declaração e 8 chaves únicas; `VMS_APP_NAME` e `ICSEE_APP_NAME` estavam duplicadas. O `.env.example` criado é documentado e contém valores vazios ou defaults não secretos.

### Variáveis encontradas no `.env` enviado (somente nomes)

`MARK_GEMINI_API_KEY`, `GEMINI_API_KEY`, `GOOGLE_API_KEY`, `JARVIS_MASTER_PASSWORD`, `JARVIS_BOOT_PASSWORD`, `VMS_APP_NAME`, `ICSEE_APP_NAME`, `VSM_APP_PATH`.

### Outras configurações lidas ou mapeadas no código ativo

| Grupo | Nomes encontrados ou suportados |
|---|---|
| Provedores LLM | `MARK_OPENAI_API_KEY`, `OPENAI_API_KEY`, `MARK_ELEVENLABS_API_KEY`, `ELEVENLABS_API_KEY`, `MARK_LLM_PROVIDER`, `MARK_LLM_MODEL`, `MARK_LLM_URL`, `OLLAMA_HOST`, `OLLAMA_MODEL`, `GEMINI_MODEL`, `JARVIS_FORCE_LOCAL` |
| Boot / sessão | `JARVIS_BOOT_PASSWORD_HASH`, `MARK_SESSION_IDLE_SEC`, `JARVIS_SKIP_FACE_BOOT`, `JARVIS_SKIP_CAMERA`, `JARVIS_CAMERA_SCAN` |
| Voz / áudio | `AUDIORELAY_PATH`, `OFFLINE_OLLAMA_MODEL`, `OFFLINE_PIPER_VOICE`, `MARK_NO_TIMING` |
| Câmeras | `VMS_APP_PATH`, `ICSEE_APP_PATH`, `CAMERA_APP_PATH`, `ICSEE_CONFIG_PATH`, `ICSEE_RTSP_URL`, `CAMERA_LOAD_DELAY_SEC`, `CAMERA_APP_NAME`, `VSM_APP_NAME` |
| Contexto | `HOME_ADDRESS` |
| Telegram | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` |
| OBS / MCP | `OBS_WS_HOST`, `OBS_WS_PORT`, `OBS_WS_PASSWORD`, `TRAINING_DATASETS_DIR`, `TRAINING_MODELS_DIR` |
| Kaggle | `KAGGLE_USERNAME`, `KAGGLE_KEY`, `KAGGLE_API_TOKEN` |
| Casa inteligente | `TUYA_DEVICE_ID`, `TUYA_IP`, `TUYA_LOCAL_KEY`, `TUYA_VERSION`, `WOL_MAC`, `WOL_BROADCAST` |
| Aplicativos externos | `BLENDER_PATH`, `GODOT_PATH`, `WATCHDOG_INTERNET_AUTO` |

Também existem referências a variáveis do próprio Windows/Linux (`APPDATA`, `LOCALAPPDATA`, `USERPROFILE`, `TEMP`, `WINDIR`, `XDG_*` etc.). Elas são variáveis do sistema operacional, não segredos que devam ser copiadas para `.env.example`.

**Ponto de privacidade:** foi encontrada uma localização residencial padrão escrita diretamente em um módulo de protocolo. Ela não foi reproduzida neste relatório. Remover esse fallback do código e obter o valor somente de `HOME_ADDRESS` é recomendado.

## 5. Auditoria de segurança dos quatro módulos solicitados

### `actions/system/_powershell_cmd_impl.py` — proteção parcial / risco alto

**O que existe:** `analyze_shell`, prefixos allowlist, `requires_owner_gate`, chamada a `core.confirm` para comandos fora da allowlist e log de auditoria.

**Problema:** `force=true` permite pular a confirmação para comandos sensíveis e também para comandos fora da allowlist. É um parâmetro da própria chamada da ferramenta; portanto, não é uma autorização humana independente. A conversão com `bool()` também pode tratar uma string não vazia (por exemplo, `"false"`) como verdadeira caso a camada de chamada não respeite o schema booleano.

**Melhoria:** remover `force` do caminho de produção ou restringi-lo a um modo administrativo explicitamente iniciado pela UI; confirmação via janela nativa com resumo do comando; revalidar o comando após confirmação; manter biometria obrigatória e falhar fechado quando o gate não estiver disponível.

### `actions/finance_shopping/compras_assistidas.py` — proteção parcial / risco alto

**O que existe:** limite de orçamento, domínio de lojas permitidas, bloqueio de rotas/palavras de pagamento, leitura de página, mascaramento de dados e prompt de senha no overlay Qt no fluxo visual. O módulo declara que não finaliza nem paga pedidos.

**Problemas:** há senha fixa de fallback no código; `parameters["senha"]` pode substituir a senha esperada; ações como adicionar ao carrinho, selecionar entrega e selecionar endereço aceitam `confirmado=true` fornecido como parâmetro da ferramenta. Esse booleano não prova consentimento humano independente.

**Melhoria:** remover a senha de fallback, obter a credencial apenas do serviço de segredos/UI, não permitir que a IA escolha a senha esperada, exigir confirmação humana independente para cada alteração de carrinho/entrega/endereço e manter checkout/pagamento sempre bloqueados. O limite atual não transforma uma confirmação da IA em consentimento do usuário.

### `actions/security/_bloqueador_intruso_rede_impl.py` — proteção parcial / risco alto

**O que existe:** lista de dispositivos confiáveis, exige `confirmed=True` para `quarantine`, cria regra do Windows Firewall e registra estado/auditoria.

**Problemas:** `confirmed` é um argumento da ferramenta, não uma confirmação independente na UI. A chamada `netsh` não valida `returncode` nem `stderr`, mas o estado é registrado como quarentena mesmo se o firewall falhar. `release` remove regra sem confirmação.

**Melhoria:** confirmação visual que exiba IP/MAC e o efeito exato; validar IP/MAC antes de compor a regra; verificar resultado do firewall e registrar falha sem declarar sucesso; exigir confirmação de liberação; manter trilha de auditoria e opção de desfazer.

### `actions/ai_core/self_program.py` e `_self_program_impl.py` — proteção parcial / risco alto

**O que existe:** o wrapper encaminha para `code_studio` no modo `self`; a implementação verifica caminho dentro do projeto, usa `core.code_engine`, análise estática e `sandbox.path_is_allowed`, e tenta `OwnerGate` antes de gravar.

**Problemas:** a exceção durante a verificação biométrica é ignorada (`except: pass`), podendo deixar o fluxo prosseguir; `write=true` é controlado pelo parâmetro da ferramenta; a gravação é feita diretamente com `write_text`, sem fluxo obrigatório de backup/hash/rollback nesta implementação.

**Melhoria:** autenticação e confirmação de UI obrigatórias e fail-closed; separar propor/aprovar/aplicar; exigir diff e resumo antes da escrita; criar backup e hash do estado anterior; gravar atomicamente; executar testes/sandbox; revalidar o hash antes de aplicar; oferecer rollback automático se validação pós-gravação falhar.

## 6. Risco transversal de autenticação

`core/owner_gate.py` contém caminhos de senha de fallback embutidos e `password_ok()` ainda aceita valores legados fixos mesmo quando existe configuração de ambiente. `core/preboot_gate.py` também usa um hash padrão quando não há hash/senha configurados. Os valores e hashes não são reproduzidos neste documento.

Isso reduz a eficácia de senhas personalizadas. A correção recomendada é remover todos os fallbacks fixos, exigir segredo configurado no primeiro uso (ou cadastro com fluxo seguro), limitar tentativas, aplicar atraso/backoff e encerrar em modo fail-closed quando a autenticação não puder ser verificada. As flags `JARVIS_SKIP_FACE_BOOT` e `JARVIS_SKIP_CAMERA` não devem ser habilitadas no ambiente normal.

## 7. Stubs e módulos parciais

### Stubs/funcionalidades que não concluem a operação prometida

| Arquivo | Evidência no código | Próxima implementação recomendada |
|---|---|---|
| `actions/misc/_leitor_png_impl.py` | A função retorna apenas a mensagem de que a skill deve ser implementada. | Abrir/validar PNG com Pillow, dimensões, modo de cor, transparência, metadados e erros; integrar o resultado ao fluxo de visão. |
| `actions/ai_core/_criador_skill_por_voz_impl.py` | O gerador grava um `_impl.py` cujo corpo apenas retorna “Skill gerada. Implemente a lógica.” | Gerar proposta real, testar AST/contrato, instalar em staging, rodar testes e somente depois habilitar hot reload. |
| `actions/desktop/_organizador_janelas_perfil_impl.py` | Salva títulos e retângulos das janelas, mas `aplicar_perfil` apenas devolve os dados; não reposiciona/restaura janelas. O fallback fora do Windows retorna uma janela de demonstração. | Guardar identificadores válidos, validar janelas abertas e aplicar tamanho/posição com API nativa do Windows; não simular sucesso. |
| `actions/smarthome/_smart_home_impl.py` | `garage_light_on` e `gate_open` passam por `_porteiro_actions`, que retorna `ok=True` sem acionar o dispositivo. | Integrar a API/relé real, verificar estado físico após o comando e retornar falha se não houver confirmação. Nunca relatar sucesso fictício em atuador físico. |

### Implementações existentes, mas simplificadas ou com escopo parcial (não são stubs vazios)

| Arquivo | Situação real observada | Melhoria recomendada |
|---|---|---|
| `actions/finance_shopping/_cacador_assinaturas_esquecidas_impl.py` | Agrupa transações por texto e considera recorrente quando há N ocorrências; não valida periodicidade mensal, intervalos, tolerância de valor ou variação de nome do comerciante. | Normalizar comerciante, datas e intervalos; classificar confiança e distinguir recorrência mensal/anual de compras repetidas. |
| `actions/productivity/_briefing_matinal_contexto_impl.py` | Combina clima e lembretes; não inclui agenda/calendário nem múltiplas fontes contextuais. | Adicionar agenda e eventos configurados, horário local, fontes indisponíveis e indicação de dados ausentes. |
| `actions/system/_hwmonitor_integration_impl.py` | Faz leitura real de CPU/RAM com `psutil` e tenta temperaturas; não é stub. | Adicionar sensores específicos do Windows/GPU e distinguir “sensor indisponível” de temperatura zero. |
| `actions/productivity/_meeting_transcriber_impl.py` | Grava áudio e tenta transcrever com Whisper; itens de ação são heurísticos. | Melhorar estado/stop de gravação, tratamento de falhas STT, timestamps, identificação de falantes opcional e revisão humana do resumo. |
| `actions/desktop/_window_manager_impl.py` | Lista/foca/minimiza conforme plataforma; o fechamento não é implementado por esse módulo em uma das rotas e remete a `computer_control`. | Unificar contrato por plataforma e reportar capacidades antes de aceitar uma ação não suportada. |
| `actions/security/_honeypot_rede_local_impl.py` | Responde “command not implemented” para comandos FTP não suportados, comportamento limitado de protocolo e não um arquivo vazio. | Documentar escopo e não tratar esse texto de protocolo como falha de todo o módulo. |
| `actions/web_media/_webhook_bridge_impl.py` | Possui função de substituição de placeholders de segredos; o nome “placeholder” é parte do recurso e não indica stub. | Manter testes para resolução de segredos e impedir exposição em logs. |

### Arquivos citados no pedido que não são stubs

- `_hwmonitor_integration_impl.py`: implementação real e curta baseada em `psutil`.
- `_cacador_assinaturas_esquecidas_impl.py`: lógica executável, embora heurística e incompleta para periodicidade.
- `_briefing_matinal_contexto_impl.py`: agrega clima/lembretes de forma simplificada.

## 8. Interface e canais remotos

| Componente | Encontrado |
|---|---|
| UI desktop | PyQt6 em `ui/` |
| HUD/canvas e painéis | `ui/hud_canvas.py`, `ui/panels.py`, `ui/widgets.py` |
| Dashboard HTTP/WebSocket | FastAPI em `dashboard/server.py` |
| Telegram | `actions/web_media/telegram_commander.py` e `_telegram_commander_impl.py` |
| WhatsApp | `actions/web_media/whatsapp_web.py`, automação via Playwright/PyAutoGUI com fluxo pendente de confirmação |
| MCP | Cliente em `core/mcp_client.py` e servidores em `mcp_servers/` |

O WhatsApp encontrado é automação do WhatsApp Web, não integração própria com a API oficial Cloud. Não exponha o Dashboard à internet sem revisão adicional de autenticação, CSRF, origem e firewall.

## 9. Outros pontos de manutenção

1. `INICIAR.bat` verifica somente se `PyQt6` pode ser importado antes de decidir se instala `requirements.txt`. Se PyQt6 estiver presente, mas outra dependência estiver faltando, o instalador pode pular a instalação. Recomenda-se no futuro trocar essa verificação por `scripts/check_deps.py` ou por um marcador de versão do ambiente.
2. `main/app.py` é grande e centraliza muitas responsabilidades. Refatorar por serviços/testes pequenos, sem reescrever o ponto de entrada.
3. Backups, caches, biometria e dados de `memory/` não devem ser incluídos em distribuição pública. O `.env` deve permanecer excluído do Git/ZIP compartilhado.
4. O `.env.example` documenta aliases e opções reconhecidas; preencher apenas o que for utilizado. Variáveis de bypass biométrico ficam comentadas como desativadas.

## 10. Ordem de execução sugerida

1. Corrigir autenticação transversal: remover senhas/hash fallback e tornar todos os gates fail-closed.
2. Corrigir módulos que podem reportar sucesso sem executar: portão/luzes e bloqueador de rede.
3. Separar confirmação humana real da entrada fornecida pela ferramenta em PowerShell e compras assistidas.
4. Implementar `leitor_png`, criador de skills com staging e restauração real de perfis de janelas.
5. Melhorar recorrência de assinaturas, briefing e transcrição de reuniões.
6. Corrigir a detecção de dependências no `INICIAR.bat`, ampliar testes em Windows e validar Python 3.12/3.13; tratar 3.14 como matriz de compatibilidade separada.

---

**Limite desta entrega:** este patch atualiza dependências, exemplo de ambiente, README e instalador. Ele documenta os riscos, mas não altera os quatro módulos críticos nem as implementações funcionais listadas como parciais. A correção de segurança precisa ser feita em patch próprio e testada isoladamente.
