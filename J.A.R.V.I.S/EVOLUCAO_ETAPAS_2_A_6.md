# Evolução do J.A.R.V.I.S. — etapas 2 a 6

**Escopo:** alterações incrementais no snapshot MARK LXI fornecido em `J.A.R.V.I.S(1).zip`. Nenhum arquivo foi publicado no GitHub. A etapa 1 (segurança crítica e autenticação) ficou intencionalmente fora deste patch.

## 2. Pipeline de voz e interrupção

- Reativado o reconhecimento de fala do usuário durante a reprodução, usando `EchoGuard` e uma janela de blocos consecutivos antes de interromper.
- Protegido o estado do `EchoGuard` com `RLock`; o caminho sem eco (por exemplo, fones) agora acumula evidência de voz para permitir a interrupção.
- A interrupção e o reenvio do áudio são encaminhados de forma thread-safe entre o callback de áudio e o loop da aplicação.
- Adicionado `providers/vad.py`, integração Silero opcional e fallback para o VAD adaptativo RMS existente.
- O Silero fica separado em `requirements-voice.txt` e `py setup.py --vad` para não instalar PyTorch por padrão.

**Limite:** não houve teste em microfone/alto-falantes reais nem benchmark de ponta a ponta. A meta de resposta percebida abaixo de 1 segundo não está certificada; depende do hardware, do modelo, da rede e da acústica.

## 3. Skill Router e MCP

- Criado `core/skill_router.py`: roteamento local determinístico por tokens, nome da ação, descrição e parâmetros, limitado a até oito ações.
- Integrado o roteador ao `PipelineEngine` local. O caminho Gemini Live mantém as declarações fixas da sessão, pois esta integração não atualiza a lista de ferramentas por turno.
- Atualizado `core/mcp_client.py` para usar um event loop persistente para as sessões e aceitar `stdio`, `streamable_http` e `sse` com o SDK MCP Python 2.x.
- A configuração resolve placeholders `${VAR}` e `${VAR:-default}`. Processos stdio recebem somente as variáveis explicitamente configuradas, evitando copiar todo o ambiente do J.A.R.V.I.S.
- `mcp_servers/_mcp_stdio.py` agora usa o servidor oficial de baixo nível do SDK 2.x quando instalado. Mantém um protocolo JSON-RPC mínimo como compatibilidade quando o SDK não está disponível; `JARVIS_MCP_LEGACY_JSONRPC=1` força esse modo para testes legados.
- Adicionado exemplo desabilitado de Streamable HTTP em `config/mcp_servers.json.example`.

**Limite:** o SDK MCP não estava instalado no ambiente de validação. A integração de rede/stdio com servidores reais não foi executada; foram testados carregamento da configuração, expansão de variáveis, loop persistente e compatibilidade JSON-RPC. O roteador atual é lexical/determinístico, não usa embeddings.

## 4. Memória híbrida e rotinas

- Criado `memory/episodic_store.py` com SQLite, FTS5, deduplicação, backfill idempotente de `episodes.jsonl`, tabela de resumos e compactação diária em Markdown.
- `memory/memory_manager.py` continua gravando no JSONL para compatibilidade, indexa cada novo episódio no SQLite e tenta Chroma quando disponível, usando FTS5 como fallback local.
- `main/background_services.py` inicia o compactador diário em daemon; a consolidação não ocupa a thread de voz/UI.
- `actions/ai_core/memory_compactor.py` expõe a compactação diária.
- O `.gitignore` passa a excluir o banco SQLite e os resumos diários gerados.

**Limite:** Chroma continua opcional; FTS5 é busca lexical e não substitui um índice vetorial por embeddings. O backfill lê até 50 mil linhas mais recentes por execução.

## 5. Actions e contratos

- Criado `core/action_contracts.py` com dataclasses para chamadas/execuções e normalização tipada de parâmetros de ferramentas.
- `core/action_loader.py` valida os valores informados, captura falhas e registra avisos quando uma ação excede seu orçamento de latência.
- Implementado leitor PNG com validação do formato/tamanho, dimensões e OCR opcional.
- Corrigido o detector de assinaturas: exige cobranças em meses distintos, valores relativamente estáveis e fonte de extrato fornecida; não cancela assinaturas.
- Geração de documentos permanece local e deixou de enviar automaticamente arquivos ao Telegram.
- Resumo PDF limita tamanho e páginas e informa que não executa OCR de PDFs digitalizados.
- Briefing matinal recebeu contexto de lembretes e resumo anterior quando disponível.
- Corrigido o retorno de caminho no criador de skills após hot reload.
- Removida importação antecipada de `pyautogui` do módulo de vídeo para permitir importação/testes em ambientes headless.

**Limite:** o orçamento `timeout_s` gera telemetria/aviso, mas não encerra à força uma thread síncrona bloqueada. A padronização completa dos 88 módulos `*_impl.py` não foi feita em massa; foram priorizados os módulos citados e os problemas que afetavam inicialização/uso.

## 6. Empacotamento, testes e documentação

- Corrigido o argumento duplicado `packages` em `setup.py`.
- Separadas dependências em `requirements.txt` (base), `requirements-local.txt` (STT/TTS), `requirements-voice.txt` (Silero/PyTorch opcional) e `requirements-heavy.txt` (OCR, Chroma e MCP SDK 2.x).
- Criadas opções `--local`, `--vad`, `--heavy`, `--browsers` e `--all`.
- Corrigidos conflitos/duplicatas do conjunto principal de dependências, inclusive OpenCV headless versus GUI e bibliotecas Windows duplicadas.
- Atualizado o README com diagrama Mermaid, instruções de instalação e limites conhecidos.
- Adicionados testes de roteamento, memória episódica, contratos de ações, barge-in e MCP.

## Validação realizada

Ambiente de validação: Linux headless, Python 3.13.5.

- **461 testes aprovados, 5 ignorados, 5 desmarcados** em:
  `python -m pytest -q tests --ignore=tests/test_resilience_hardening.py -k 'not test_master_password_default and not test_preboot_password_hash and not test_preboot_skip_env and not test_boot_biometrics_skip and not test_password_gate_master'`
- `compileall` em `core`, `providers`, `main`, `memory`, `actions`, `mcp_servers` e `tests`: aprovado.
- Os quatro arquivos de requirements foram lidos pelo parser `packaging.requirements`: aprovado.
- `python setup.py --help`: aprovado.
- `python setup.py egg_info`: aprovado.

### Testes não executados ou excluídos

- A suíte completa de autenticação não foi validada por este patch. `tests/test_resilience_hardening.py` interrompe a coleta ao importar `password_ok` de `core.boot_biometrics`, símbolo que não existe nessa versão. Cinco outros testes dependem de senhas/hash padrão antigos, bypass de preboot ou do mesmo import ausente. Foram excluídos por dependerem da etapa 1; não restaurei senhas padrão nem bypass de autenticação.
- Não houve instalação integral de dependências, teste Windows, teste físico de áudio/câmera, teste real do SDK MCP, nem execução do Silero. Os pacotes MCP e Silero não estavam instalados no ambiente de validação.
- Python 3.14 não foi testado. O código é sintaticamente compatível com Python 3.11+ no snapshot, mas wheels nativas e dependências de terceiros em Python 3.14 precisam de validação no Windows.

## Aplicação

1. Faça backup da pasta do projeto.
2. Extraia o ZIP na raiz de `J.A.R.V.I.S`, preservando os caminhos internos.
3. Não substitua seu `.env`: este patch não inclui `.env`, chaves, senhas, `config/api_keys.json`, dados de memória nem bancos locais.
4. Instale somente os extras necessários: `py setup.py`; `py setup.py --local` para STT/TTS; `py setup.py --vad` somente se quiser instalar Silero/PyTorch; `py setup.py --heavy` para MCP/Chroma/OCR.

As alterações são apenas locais. Nenhum commit ou publicação no GitHub foi realizado.
