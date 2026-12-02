# Guia de Instalação Completa — JarvisOS Windows Edition v3.0 GOLD

**Destino:** `C:\JARVIS`  
**Hardware alvo:** Intel Core i7-12H · NVIDIA RTX 4050 (6 GB) · 16 GB RAM · Case Sate AX-322 em `J:\`

Este manual assume um **Windows 10/11 limpo** e leva você do zero ao HUD com voz offline, Ollama na GPU, mini data center e boot cinematográfico.

---

## Índice

1. [Preparação do Hardware e Mini Data Center (Sate AX-322)](#capítulo-1--preparação-do-hardware-e-do-mini-data-center-case-sate-ax-322)
2. [Motores Base (NVIDIA, Python, Git, Node, LibreHardwareMonitor)](#capítulo-2--instalação-dos-motores-base-no-windows-ordem-exata)
3. [Ollama + qwen2.5-coder:7b (jarvis-os-coder)](#capítulo-3--instalação-e-configuração-do-ollama--qwen25-coder7b-100-offline)
4. [Voz Offline (Whisper + Piper / SAPI5)](#capítulo-4--configuração-completa-de-voz-offline)
5. [Gemini API (Modo Online opcional)](#capítulo-5--configuração-opcional-da-chave-api-do-gemini-modo-online)
6. [Apps, Jogos, Rede e Celular](#capítulo-6--softwares-integrados-jogos-e-acesso-remoto-pelo-celular)
7. [Boot JarvisOS + Emergência + FAQ](#capítulo-7--ativação-do-jarvisos-no-boot--kit-de-emergência)

---

## Capítulo 1 — Preparação do Hardware e do Mini Data Center (Case Sate AX-322)

### 1.1 Montagem física

1. Desligue a fonte 12V do case.
2. Abra o Sate AX-322 e fixe o HD 3.5" nos trilhos (SATA + alimentação).
3. Feche o case, conecte a fonte 12V e ligue o botão de power do case.
4. Conecte o cabo USB **3.0 (porta azul)** ao notebook/PC.

### 1.2 Formatar em NTFS e fixar letra `J:`

> **Por que NTFS?** Modelos como `qwen2.5-coder:7b` geram arquivos **> 4 GB**. FAT32 **não suporta**.

1. `Win + X` → **Gerenciamento de Disco** (`diskmgmt.msc`).
2. Localize o disco novo (não inicializado ou com partição antiga).
3. Clique com o botão direito → **Novo Volume Simples** (ou formate se já existir).
4. Sistema de arquivos: **NTFS** · Rótulo: `JarvisData` · Atribua a letra **`J`**.
5. Confirme. No Explorer deve aparecer `J:\`.

### 1.3 Desativar suspensão seletiva USB

Para o HD **não dormir** no meio de uma inferência:

1. Painel de Controle → Opções de Energia → **Alterar configurações do plano** → **Alterar configurações de energia avançadas**.
2. **Configurações de USB** → **Suspensão seletiva de USB** → **Desativado** (na bateria e na tomada).

Ou, após instalar o JarvisOS, o `INSTALAR_JARVIS_OS.bat` já aplica `powercfg` para isso.

### 1.4 Estrutura automática em `J:\`

Com `J:` presente, o sistema cria:

```text
J:\Jarvis_Memory\
  Ollama\          ← modelos Ollama (OLLAMA_MODELS)
  memory\          ← memória / house_map / biometrics
  backups\
  cache\
  logs\
```

O código permanece em `C:\JARVIS` (SSD, rápido). Dados pesados vão para `J:\`.

---

## Capítulo 2 — Instalação dos Motores Base no Windows (Ordem Exata)

### 2.1 Drivers NVIDIA & CUDA (RTX 4050)

1. Instale o driver Game Ready ou Studio mais recente em [nvidia.com/drivers](https://www.nvidia.com/Download/index.aspx).
2. Abra **PowerShell** e valide:

```powershell
nvidia-smi
```

Você deve ver **RTX 4050** e memória **6144 MiB**. Sem isso o Ollama cai em CPU (muito mais lento).

### 2.2 Python 3.10 ou 3.11 (64-bit)

1. Baixe em [python.org/downloads](https://www.python.org/downloads/).
2. **Marque** ✅ **Add python.exe to PATH**.
3. Instale e valide:

```powershell
python --version
pip --version
```

### 2.3 Git e Node.js LTS

- **Git:** [git-scm.com](https://git-scm.com/) (padrão).
- **Node.js LTS:** [nodejs.org](https://nodejs.org/) — necessário para:

```powershell
npm install -g @openai/codex
```

### 2.4 LibreHardwareMonitor (temperatura real do i7-12H)

1. Baixe o release em [LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor/releases).
2. Extraia e execute `LibreHardwareMonitor.exe`.
3. Menu **Options**:
   - ✅ Start minimized
   - ✅ Minimize to tray
   - ✅ Run on Windows startup
4. O HUD lê sensores via WMI `root\LibreHardwareMonitor`. Sem isso, a temperatura da CPU pode aparecer como “aguardando sensor”.

---

## Capítulo 3 — Instalação e Configuração do Ollama + qwen2.5-coder:7b (100% Offline)

### 3.1 Instalar Ollama for Windows

1. Baixe em [ollama.com](https://ollama.com/download).
2. Instale e confirme:

```powershell
ollama --version
```

### 3.2 Variáveis de ambiente (modelos no HD `J:`)

1. Win → “variáveis de ambiente” → Variáveis do usuário:
   - `OLLAMA_MODELS` = `J:\Jarvis_Memory\Ollama`
   - `OLLAMA_FLASH_ATTENTION` = `1`
2. Se `J:` não existir ainda, use `C:\JARVIS\Ollama` temporariamente.
3. **Feche e reabra** o terminal após salvar.

### 3.3 Extrair o JarvisOS e SETUP

1. Extraia **todo** o conteúdo do ZIP em **`C:\JARVIS`** (arquivos na raiz, não em subpasta extra).
2. Clique com o botão direito em `INSTALAR_JARVIS_OS.bat` → **Executar como administrador**.

O script:

- Cria `.venv` e instala `requirements*.txt`
- Desativa suspensão USB seletiva
- Executa `ollama pull qwen2.5-coder:7b`
- Executa `ollama create jarvis-os-coder -f C:\JARVIS\Modelfile`

### 3.4 Verificação manual (opcional)

```powershell
ollama pull qwen2.5-coder:7b
ollama create jarvis-os-coder -f C:\JARVIS\Modelfile
ollama list
ollama ps
```

Com `OLLAMA_FLASH_ATTENTION=1` e `num_gpu 99` no Modelfile, o modelo deve aparecer com uso de **GPU**.

### 3.5 Primeiro start

```powershell
cd C:\JARVIS
.\INICIAR_OFFLINE.bat
```

---

## Capítulo 4 — Configuração Completa de Voz Offline

### 4.1 Microfone

1. Configurações do Windows → Sistema → Som → **Entrada**.
2. Selecione o microfone correto e teste o medidor de volume.
3. Desative “Aprimoramentos” excessivos se houver eco.
4. No JarvisOS, Control Center **F2 → Áudio & Voz** (quando disponível) ou deixe o padrão Faster-Whisper (`providers/stt_whisper.py`).

### 4.2 Wake Word “Jarvis”

- Fale claramente: **“Jarvis”** + comando.
- Se o ambiente for ruidoso, aproxime o microfone e reduza o ganho do Windows.

### 4.3 TTS (falar)

1. **Piper** (neural, PT-BR): modelos `.onnx` em `cache/piper/` (o setup pode baixar dependências de voz).
2. **Fallback SAPI5** (Windows): `providers/tts_system.py` — funciona sem download extra.
3. Ajuste velocidade/tom no **Control Center F2**.

---

## Capítulo 5 — Configuração Opcional da Chave API do Gemini (Modo Online)

1. Acesse [Google AI Studio](https://aistudio.google.com/) → **Get API key**.
2. No HUD: **F2 → Cérebro & IA** → cole a chave → **Salvar**.
   - Ou edite com cuidado `C:\JARVIS\config\api_keys.json` (`gemini_api_key`).
3. Alternância:
   - Voz: *“Jarvis, mudar para modo online”* / *“usar gemini”*
   - Voz: *“Jarvis, mudar para modo offline”* / *“usar qwen”*
   - Clique no badge **OFFLINE / ONLINE** no topo do HUD.

Sem internet ou sem chave, o modo online **é recusado com segurança** e o Qwen local permanece ativo.

---

## Capítulo 6 — Softwares Integrados, Jogos e Acesso Remoto pelo Celular

### 6.1 Apps e jogos

| App | Como o JarvisOS abre |
|-----|----------------------|
| Opera GX | PATH / protocolo |
| VS Code | `code` + Continue → `http://127.0.0.1:11434` |
| Codex CLI | `npm i -g @openai/codex` · wrapper offline |
| Fortnite | Epic protocol |
| Minecraft Bedrock | `minecraft://` |

**Modo jogo:** *“Jarvis, modo jogo”* ou *“abrir fortnite”*  
→ `ollama stop` (libera **6 GB VRAM**) · plano Alto Desempenho · sobe o jogo.  
**Voltar:** *“voltar para o jarvisos”* → recarrega o modelo.

### 6.2 Share de rede do Data Center

```powershell
powershell -ExecutionPolicy Bypass -File C:\JARVIS\INSTALAR_JARVIS_OS.ps1 (etapa 5 — SMB)
```

Acesso na LAN: `\\SEU-PC\Jarvis_Memory`

### 6.3 Tailscale + PWA no celular

1. Instale [Tailscale](https://tailscale.com/) no PC e no celular (mesma conta).
2. Com o JarvisOS rodando, o servidor PWA sobe em segundo plano no pre-boot.
3. No celular (mesma tailnet): abra `http://<nome-do-pc>:8000` (ou a porta configurada) e autentique com o token de acesso remoto.

### 6.4 Mapa da casa

- Fotos em `memory/house_map/` (ou `J:\Jarvis_Memory\memory\house_map\`)
- Dimensões em `house_dimensions.json`
- Voz: *“tamanho do meu quarto”*, *“metros quadrados da casa”*, *“quantos BTUs no escritório”*
- Control Center **F2 → Mapa da Casa** (cadastro visual)

---

## Capítulo 7 — Ativação do JarvisOS no Boot + Kit de Emergência

### 7.1 Teste seguro (sem alterar o logon)

```powershell
cd C:\JARVIS
.\INICIAR_OFFLINE.bat
```

Ou só o seletor:

```powershell
.\INICIAR_BOOT_SELECTOR.bat
```

Fluxo: **Boot Selector → Pre-Boot Loading (cinematográfico) → HUD + saudação por voz**.

### 7.2 Ativar no logon do Windows

```powershell
powershell -ExecutionPolicy Bypass -File C:\JARVIS\ATIVAR_BOOT_JARVIS.ps1
```

Isso aponta `HKCU\...\Winlogon\Shell` para `INICIAR_BOOT_SELECTOR.bat` (com backup). Faça **logoff/login**.

### 7.3 Emergência — voltar ao Windows normal

1. **Ctrl+Alt+W** na tela de boot ou pre-boot.
2. **Ctrl+Shift+Esc** → Arquivo → Executar nova tarefa → `explorer.exe`.
3. `powershell -ExecutionPolicy Bypass -File C:\JARVIS\RESTAURAR_WINDOWS_PADRAO.ps1`

### 7.4 FAQ / Solução de problemas

| Problema | Solução |
|----------|---------|
| Ollama não usa RTX 4050 | Atualize driver; `nvidia-smi`; `OLLAMA_FLASH_ATTENTION=1`; reinicie `ollama serve` |
| `J:` mudou de letra | `diskmgmt.msc` → altere de volta para **J**; ou defina `JARVIS_DATA_DIR` |
| Microfone mudo | Som do Windows → dispositivo padrão → permissões do app |
| Porta 8000 ocupada | Feche o processo ou altere a porta do PWA no config do servidor |
| Script PS1 bloqueado | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| Temperatura CPU N/A | Abra LibreHardwareMonitor e deixe em bandeja |
| Modelo > 4 GB falha no J: | Formate **NTFS** (não FAT32) |

---

## Checklist rápido

- [ ] HD no Sate AX-322 · USB 3.0 · letra **J:** · **NTFS**
- [ ] USB selective suspend **off**
- [ ] `nvidia-smi` mostra RTX 4050
- [ ] Python no PATH · Git · Node (Codex)
- [ ] LibreHardwareMonitor no startup
- [ ] Ollama instalado · `OLLAMA_MODELS=J:\Jarvis_Memory\Ollama`
- [ ] ZIP em `C:\JARVIS` · `INSTALAR_JARVIS_OS.bat` (Admin)
- [ ] `ollama list` contém `jarvis-os-coder`
- [ ] `INICIAR_OFFLINE.bat` abre o HUD
- [ ] (Opcional) Gemini key · Tailscale · Boot no logon

**Documentação visual interativa:** abra `GUIA_INSTALACAO.html` no navegador.
