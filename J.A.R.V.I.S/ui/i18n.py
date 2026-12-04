"""Traduções visíveis da interface para português brasileiro.

Auditoria: GDEV4Jarvis.
"""

from PyQt6.QtCore import QEvent, QObject
from PyQt6.QtWidgets import QApplication, QAbstractButton, QComboBox, QGroupBox, QLabel, QLineEdit, QTabWidget, QWidget


TRADUCOES = {
    "Home": "Início", "Dashboard": "Painel", "Phone": "Telefone",
    "Smart Home": "Casa Inteligente", "Hand Space": "Espaço Gestual",
    "Voice & AI": "Voz e IA", "Settings": "Configurações", "Chat": "Conversa",
    "INITIALISING": "INICIALIZANDO", "LISTENING": "OUVINDO", "THINKING": "PENSANDO",
    "PROCESSING": "PROCESSANDO", "SPEAKING": "FALANDO", "SLEEPING": "EM ESPERA", "MUTED": "MUTADO",
    "Compact Mode": "Modo compacto", "Copy": "Copiar", "Copy key": "Copiar chave",
    "Copied": "Copiado", "Copied ✓": "Copiado ✓", "New key": "Nova chave",
    "Remote control": "Controle remoto", "Remote Control": "Controle remoto",
    "Scan with your phone to control this PC": "Escaneie com o celular para controlar este computador",
    "Fullscreen": "Tela cheia", "Clear conversation": "Limpar conversa",
    "Conversation": "Conversa", "Attach a file": "Anexar arquivo", "Cancel": "Cancelar",
    "Confirm": "Confirmar", "Apply": "Aplicar", "Save": "Salvar", "Close": "Fechar",
    "Open apps": "Abrir aplicativos", "Search web": "Pesquisar na web", "System info": "Informações do sistema",
    "Create task": "Criar tarefa", "Always here. Always listening.": "Sempre aqui. Sempre ouvindo.",
    "Your AI Assistant": "Seu assistente de IA", "CONNECT": "CONECTAR", "CONNECTING…": "CONECTANDO…",
    "Online": "Conectado", "Offline": "Desconectado", "CONNECT TO PC": "CONECTAR AO COMPUTADOR",
    "QUICK ACTIONS": "AÇÕES RÁPIDAS", "LIVE LOG": "REGISTRO AO VIVO",
    "Pairing key from Dashboard": "Chave de pareamento do Painel",
    "Ask anything…": "Digite sua mensagem…", "Status": "Estado", "Help": "Ajuda",
    "Mute": "Mutar", "Unmute": "Ativar microfone", "DISCONNECT": "DESCONECTAR",
    "Remote dashboard unavailable.": "Painel remoto indisponível.",
    "Microphone": "Microfone", "Audio": "Áudio", "General": "Geral",
    "Appearance": "Aparência", "About": "Sobre", "Theme": "Tema", "Accent color": "Cor de destaque",
    "Voice": "Voz", "Language": "Idioma", "Notifications": "Notificações", "Security": "Segurança",
    "Plugins": "Extensões", "Enable": "Ativar", "Disable": "Desativar", "Enabled": "Ativado", "Disabled": "Desativado",
    "On": "Ativado", "Off": "Desativado", "Yes": "Sim", "No": "Não", "Back": "Voltar",
    "Next": "Avançar", "Previous": "Anterior", "Search": "Pesquisar", "Refresh": "Atualizar",
    "Loading…": "Carregando…", "Ready": "Pronto", "Error": "Erro", "Warning": "Aviso",
    "Choose a file": "Escolha um arquivo", "Browse": "Procurar", "Open": "Abrir",
    "Reset": "Redefinir", "Default": "Padrão", "Custom": "Personalizado",
    "Home profile": "Perfil pessoal", "Work profile": "Perfil de trabalho", "Game profile": "Perfil de jogo",
    "Push-to-talk": "Pressione para falar", "Open microphone": "Microfone aberto",
    "Hold Ctrl+Space to talk": "Segure Ctrl+Espaço para falar",
    "Clear screen": "Limpar tela", "Restart audio": "Reiniciar áudio",
    "INITIALIZING": "INICIALIZANDO", "SPEECH": "FALA", "THINKING…": "PENSANDO…",
    "Processing…": "Processando…", "Listening…": "Ouvindo…", "Speaking…": "Falando…",
    "3D model": "Modelo 3D", "Accent colour": "Cor de destaque", "Add my face": "Adicionar meu rosto",
    "Alert on unknown faces": "Avisar sobre rostos desconhecidos", "Animation speed": "Velocidade da animação",
    "Apply devices": "Aplicar dispositivos", "Assistant name": "Nome do assistente",
    "Audio devices": "Dispositivos de áudio", "Auto-lock when I leave": "Bloquear automaticamente quando eu sair",
    "Automatic day / night": "Alternar entre tema claro e escuro automaticamente", "Behaviour": "Comportamento",
    "Boot intro": "Animação de inicialização", "Change PIN": "Alterar PIN", "Check for updates": "Verificar atualizações",
    "Check for updates automatically": "Verificar atualizações automaticamente", "Choose repository…": "Escolher repositório…",
    "Choose “Nothing” to disable a gesture.": "Escolha “Nenhum” para desativar um gesto.",
    "Click a box and press the keys you want. Works while the Jarvis window has focus.": "Clique no campo e pressione as teclas desejadas. Funciona quando a janela do JARVIS está em foco.",
    "Connect": "Conectar", "Cursor reach": "Alcance do cursor", "Delete all saved faces": "Apagar todos os rostos salvos",
    "Developer overlay": "Sobreposição de desenvolvedor", "Effects": "Efeitos", "Enable face recognition": "Ativar reconhecimento facial",
    "Enable gesture control": "Ativar controle por gestos", "Enter your Gemini API key to bring the assistant online.": "Informe sua chave de API do Gemini para ativar o assistente.",
    "Face ID": "Identificação facial", "Face lock": "Bloqueio facial", "Forget": "Esquecer",
    "GPU acceleration": "Aceleração da GPU", "GPU hologram renderer": "Renderizador holográfico da GPU",
    "Game HUD & Voice Trainer": "HUD de jogos e treino de voz", "Git repository": "Repositório Git",
    "Greet by voice": "Saudação por voz", "Hand Space page": "Página Espaço Gestual",
    "Hand Space — browse your drives and folders with your hands": "Espaço Gestual — navegue pelas unidades e pastas usando as mãos",
    "Hand gestures": "Gestos com as mãos", "Hand-controlled cursor": "Cursor controlado pela mão", "Hotkey": "Atalho de teclado",
    "In-game overlay": "Sobreposição durante o jogo", "LAN only: addresses outside your home network and HTTP redirects are refused. No cloud. ": "Somente rede local: endereços externos e redirecionamentos HTTP são recusados. Sem nuvem.",
    "Launch at login": "Iniciar ao entrar no sistema", "Local smart home": "Casa inteligente local",
    "Lock Jarvis with my face": "Bloquear o JARVIS com meu rosto", "Lock now": "Bloquear agora",
    "Meeting reminders need Google connected — say “connect Google”. You can also say: “turn off battery reminders”.": "Os lembretes de reuniões precisam do Google conectado — diga “conectar ao Google”. Você também pode dizer “desativar lembretes de bateria”.",
    "Modules": "Módulos", "Morning brief": "Resumo da manhã", "No devices yet — press “Scan network” or say “add a Shelly called Desk lamp at 192.168.1.20”.": "Ainda não há dispositivos — selecione “Buscar na rede” ou diga “adicione uma Shelly chamada Luminária da mesa em 192.168.1.20”.",
    "No plugins found.": "Nenhuma extensão encontrada.", "Nobody saved yet.": "Nenhum rosto salvo.",
    "Nothing remembered yet.": "Ainda não há itens na memória.", "Nudges": "Lembretes proativos", "Opacity": "Opacidade",
    "Open now": "Abrir agora", "Open overlay": "Abrir sobreposição", "Open plugin store": "Abrir catálogo de extensões",
    "Performance": "Desempenho", "Plugin settings": "Configurações da extensão", "Position": "Posição",
    "Profile": "Perfil", "Push-to-talk": "Pressione para falar", "Quiet hours": "Horário de silêncio",
    "Reminders": "Lembretes", "Remote control (phone)": "Controle remoto (celular)", "Remove": "Remover",
    "Rendering quality": "Qualidade de renderização", "Reset shortcuts": "Redefinir atalhos", "Reset to defaults": "Restaurar padrões",
    "Response speed": "Velocidade de resposta", "Save names": "Salvar nomes", "Save plugin settings": "Salvar configurações da extensão",
    "Saved people": "Pessoas reconhecidas", "Say them aloud": "Ler em voz alta", "Scan network": "Buscar na rede",
    "Show / hide": "Mostrar / ocultar", "Show performance stats": "Mostrar métricas de desempenho",
    "Sleep / wake now": "Dormir / despertar agora", "Smart nudges": "Lembretes inteligentes", "Startup": "Inicialização",
    "Tip: drag the model to rotate it · double-click to switch": "Dica: arraste o modelo para girá-lo · clique duas vezes para alternar",
    "Toggle": "Alternar", "Use my hand as the mouse": "Usar minha mão como mouse", "Version": "Versão",
    "Wake word": "Palavra de ativação", "Welcome": "Boas-vindas", "What each gesture does": "O que cada gesto faz",
    "Window": "Janela", "Your name": "Seu nome", "⚠  Confirm action": "⚠  Confirmar ação",
    "⚠  UNKNOWN PERSON": "⚠  PESSOA NÃO RECONHECIDA", "An unrecognised face is in front of the camera": "Há um rosto não reconhecido diante da câmera",
    "CAMERA": "CÂMERA", "CLIPBOARD": "ÁREA DE TRANSFERÊNCIA", "Full screen (Esc to exit)": "Tela cheia (Esc para sair)",
    "Listening": "Ouvindo", "Microphone": "Microfone", "Audio": "Áudio", "General": "Geral",
    "Appearance": "Aparência", "Effects": "Efeitos", "Modules": "Módulos", "Voice": "Voz", "Settings": "Configurações",
    "Mute / unmute": "Mutar / ativar microfone", "Compact mode": "Modo compacto",
    "Full screen": "Tela cheia", "Clear screen": "Limpar conversa", "Remote control": "Controle remoto",
    "The assistant is listening": "O assistente está ouvindo", "Press to speak": "Pressione para falar",
    "Open settings": "Abrir configurações", "Open dashboard": "Abrir painel",
    "Camera": "Câmera", "Memory": "Memória", "Checking for updates…": "Verificando atualizações…",
    "Desktop shortcut created": "Atalho na área de trabalho criado", "Face not saved — try again": "Rosto não salvo — tente novamente",
    "Names saved": "Nomes salvos", "Opened the Documents folder": "Pasta Documentos aberta",
    "Opened the web browser": "Navegador aberto", "Screenshot saved": "Captura de tela salva",
    "SYS: API key saved.": "SISTEMA: chave de API salva.",
    "SYS: An unrecognised face is in front of the camera.": "SISTEMA: há um rosto não reconhecido diante da câmera.",
    "SYS: Downloading wake-word model…": "SISTEMA: baixando o modelo de palavra de ativação…",
    "SYS: Face lock on.": "SISTEMA: bloqueio facial ativado.",
    "SYS: Face recognition on — the camera is in use. (First start downloads ~37 MB of models.)": "SISTEMA: reconhecimento facial ativado — a câmera está em uso. (Na primeira inicialização, serão baixados cerca de 37 MB em modelos.)",
    "SYS: GPU rendering is unavailable on this system — switched to software mode. Restart Jarvis.": "SISTEMA: a renderização pela GPU está indisponível — o modo por software foi ativado. Reinicie o JARVIS.",
    "SYS: Gesture control on — the camera is in use.": "SISTEMA: controle por gestos ativado — a câmera está em uso.",
    "SYS: Installing update…": "SISTEMA: instalando atualização…",
    "SYS: Plugin store needs the remote dashboard (pip install fastapi uvicorn cryptography).": "SISTEMA: o catálogo de extensões precisa do painel remoto (FastAPI, Uvicorn e cryptography).",
    "SYS: Remote dashboard unavailable.": "SISTEMA: painel remoto indisponível.",
    "Set a PIN first — Settings → Face ID": "Defina um PIN primeiro — Configurações → Identificação facial",
    "✊ Hand cursor stopped": "✊ Cursor controlado pela mão interrompido", "🔓 Unlocked": "🔓 Desbloqueado",
    "Boot intro: on": "Animação de inicialização ativada", "Boot intro: off": "Animação de inicialização desativada",
    "Automatic day / night: off": "Tema claro e escuro automático desativado",
    "Automatic day / night: on": "Tema claro e escuro automático ativado",
    "Face the camera in good light for a few seconds. Add the same person twice (with and without glasses) for better accuracy.": "Olhe para a câmera em um ambiente bem iluminado por alguns segundos. Cadastre a mesma pessoa duas vezes (com e sem óculos) para melhorar a precisão.",
    "Shortcuts": "Atalhos",
    "Voice waveform ring": "Anel de ondas sonoras da voz",
    "Exit full screen (Esc)": "Sair da tela cheia (Esc)",
    "Gemini API key": "Chave da API do Gemini",
    "LAN only: addresses outside your home network and HTTP redirects are refused. No cloud. The phone app controls it through the same encrypted link.": "Somente rede local: endereços fora da rede residencial e redirecionamentos HTTP são recusados. Sem nuvem. O aplicativo do celular controla este computador pelo mesmo link criptografado.",
    "Name, e.g. Akmal": "Nome, por exemplo, Akmal",
    "PHONE SCREEN": "TELA DO CELULAR",
    "Pause (Space)": "Pausar (Espaço)",
    "Saved ✓": "Salvo ✓",
    "Scanning your network…": "Buscando dispositivos na rede…",
    "Testing…": "Testando…",
    'Quick Actions': 'Ações rápidas',
    'System Performance': 'Desempenho do sistema',
    "Today's Tasks": 'Tarefas de hoje',
    'Recent Activity': 'Atividade recente',
    'Workouts · last 7 days': 'Treinos · últimos 7 dias',
    'Open Folder': 'Abrir pasta',
    'Screenshot': 'Captura de tela',
    'Play Music': 'Tocar música',
    'Calculator': 'Calculadora',
    'Notepad': 'Bloco de notas',
    'Search Web': 'Pesquisar na web',
    'A quiet day so far': 'O dia está tranquilo por enquanto',
    'Plan it, tick it off, enjoy the calm.': 'Planeje, conclua e aproveite a tranquilidade.',
    'Add a task': 'Adicionar tarefa',
    'Add a task...': 'Adicionar tarefa...',
    'just now': 'agora',
    'Calls, messages and notifications from your paired Android phone': 'Chamadas, mensagens e notificações do celular Android conectado',
    'No phone connected': 'Nenhum celular conectado',
    'Pair an Android phone to see its battery and notifications.': 'Conecte um celular Android para ver a bateria e as notificações.',
    'Find phone': 'Localizar celular',
    'Notifications': 'Notificações',
    'Phone not connected.': 'Celular não conectado.',
    'Open the Jarvis App on your phone and pair it from Remote Control.': 'Abra o aplicativo JARVIS no celular e conecte-o pelo Controle remoto.',
    'Messages': 'Mensagens',
    'Calls': 'Chamadas',
    'Actions': 'Ações',
    'Search messages': 'Pesquisar mensagens',
    'No messages yet.': 'Ainda não há mensagens.',
    'Previews are read-only and kept in memory only.': 'As prévias são somente para leitura e ficam apenas na memória.',
    'A glass card that floats in Hand Space': 'Cartão de vidro flutuante no Espaço Gestual',
    "A ring around the 3D model that moves with Jarvis' voice and mouth shapes": 'Anel ao redor do modelo 3D sincronizado com a voz e os movimentos da boca do JARVIS',
    'A short "Initializing core… Online" sequence when Jarvis starts': 'Sequência breve de inicialização ao abrir o JARVIS',
    'Auto drops detail when the PC is struggling': 'Reduz os detalhes automaticamente quando o computador está sobrecarregado',
    'Brightness': 'Brilho',
    'Choose folder…': 'Escolher pasta…',
    'Click to detach': 'Clique para desacoplar',
    'Colours, 3D model and visual effects — applied instantly': 'Cores, modelo 3D e efeitos visuais — aplicados na hora',
    'Connect YouTube': 'Conectar ao YouTube',
    'Control Jarvis and your PC by showing a hand to the camera': 'Controle o JARVIS e o computador mostrando a mão para a câmera',
    'DEV OVERLAY': 'SOBREPOSIÇÃO DE DESENVOLVEDOR',
    'Daylight theme from 07:00 to 19:00, your chosen theme in the evening and at night': 'Tema claro das 7h às 19h; à noite, usa o tema escolhido',
    'Draws the Holo model with shaders on the graphics card (very low CPU). Switches itself off if unsupported.': 'Renderiza o modelo Holo com shaders na placa gráfica, usando pouca CPU. Desativa o recurso se não houver suporte.',
    'Enable or disable extensions and configure them': 'Ative, desative e configure extensões',
    'Esc or the ✕ in the corner leaves Hand Space. A held fist also stops hand mouse control.': 'Pressione Esc ou o ✕ no canto para sair do Espaço Gestual. Fechar a mão também interrompe o controle do mouse.',
    'Everything the assistant remembers about you — stored locally': 'Tudo de que o assistente se lembra sobre você — armazenado localmente',
    'FPS and frame time under the command bar': 'FPS e tempo de quadro abaixo da barra de comandos',
    'Fast reacts after ~0.3 s but may misfire; Careful waits ~0.7 s': 'Rápido reage em ~0,3 s, mas pode errar; Preciso aguarda ~0,7 s',
    'Game HUD, local smart home and the developer overlay': 'HUD de jogos, casa inteligente local e sobreposição de desenvolvedor',
    'Gestures': 'Gestos',
    'Give the card a name': 'Dê um nome ao cartão',
    'Greeting with weather and news on first start': 'Saudação com previsão do tempo e notícias na primeira inicialização',
    'Hang up': 'Desligar',
    'High = small hand movements cover the whole screen': 'Alto = pequenos movimentos da mão percorrem a tela inteira',
    'How the assistant addresses you': 'Como o assistente deve chamar você',
    'How the assistant speaks and listens': 'Como o assistente fala e escuta',
    'INCOMING CALL': 'CHAMADA RECEBIDA',
    'Identity, startup and window behaviour': 'Identidade, inicialização e comportamento da janela',
    'Incoming call': 'Chamada recebida',
    'Jarvis says hello when a saved person shows up': 'O JARVIS cumprimenta quando reconhece alguém cadastrado',
    'Jarvis speaks up when it matters — and stays quiet otherwise': 'O JARVIS avisa quando é importante e fica em silêncio no restante do tempo',
    'Let Jarvis recognise the people it sees through the camera': 'Permitir que o JARVIS reconheça as pessoas diante da câmera',
    'Locks after this long without a saved face in view': 'Bloqueia após este tempo sem reconhecer um rosto cadastrado',
    'Look at the camera — or enter your password': 'Olhe para a câmera ou digite sua senha',
    'Looks for a new version once every 12 hours': 'Procura uma nova versão a cada 12 horas',
    'Manually toggle the wake-word state': 'Ativa ou desativa manualmente a palavra de ativação',
    'Meeting, battery and workout reminders without asking': 'Lembretes de reuniões, bateria e exercícios sem precisar pedir',
    'New card': 'Novo cartão',
    'No cards yet — press “New card” to make the first one.': 'Ainda não há cartões — selecione “Novo cartão” para criar o primeiro.',
    'No new notifications.\nSMS, WhatsApp and Telegram previews show up here.': 'Nenhuma notificação nova.\nAs prévias de SMS, WhatsApp e Telegram aparecem aqui.',
    'No nudges at all between these times': 'Não mostrar lembretes proativos nestes horários',
    'Off: they only appear on screen. Jarvis never interrupts while it is talking': 'Desativado: os avisos aparecem somente na tela. O JARVIS não interrompe a própria fala',
    'Pick another one if the wrong camera opens': 'Escolha outra câmera se a errada abrir',
    'Player settings': 'Configurações do reprodutor',
    'Recent calls': 'Chamadas recentes',
    'Reject': 'Recusar',
    'Rotation and background motion': 'Rotação e movimento do plano de fundo',
    'Save card': 'Salvar cartão',
    'Say “Hey Jarvis” to wake the assistant': 'Diga “Hey Jarvis” para despertar o assistente',
    'Scanning…': 'Buscando…',
    'Scenes': 'Cenas',
    'Show a warning when someone not saved is at the camera': 'Avisar quando uma pessoa não cadastrada aparecer diante da câmera',
    'Shown in the header and used in conversation': 'Exibido no cabeçalho e usado nas conversas',
    'Six ways to move things — no controller needed': 'Seis formas de mover itens — sem precisar de controle',
    'Start automatically when you sign in': 'Iniciar automaticamente ao entrar no sistema',
    'Use built-in cards': 'Usar cartões integrados',
    'Which screen corner the HUD sits in': 'Em qual canto da tela a HUD aparece',
    'Works while any program has focus (Windows). Applied immediately.': 'Funciona mesmo com outro programa em foco (Windows). Aplicado imediatamente.',
    'Write the note…': 'Escreva a anotação…',
    'Your cards': 'Seus cartões',
    'Add device': 'Adicionar dispositivo',
    'Scan network': 'Buscar na rede',
    'Snapshot': 'Captura rápida',
    'All off': 'Desligar tudo',
    'Wake': 'Despertar',
    'Send file to phone…': 'Enviar arquivo para o celular…',
    'Add': 'Adicionar',
    'Add a task…': 'Adicionar uma tarefa…',
    'Answer': 'Atender',
    'Ask me anything…': 'Pergunte o que quiser…',
    'Calls on the phone show up here — incoming, answered and missed.': 'As chamadas do celular aparecem aqui: recebidas, atendidas e perdidas.',
    'Index finger moves the cursor · pinch = click / drag · pinch thumb + middle = right click · ✌ + move = scroll · hold a fist to stop. While on, the one-shot gestures below are paused.': 'O indicador move o cursor · pinça = clicar ou arrastar · polegar e dedo médio em pinça = clique direito · ✌ + movimento = rolar · feche a mão para parar. Os gestos abaixo ficam pausados enquanto este controle estiver ativo.',
    "Jarvis stays locked — no voice, no commands, no remote control — until a saved face is seen or the PIN is typed. It locks on start and after you leave. A photo could fool a face match, so this keeps casual visitors out; it isn't strong security.": 'O JARVIS permanece bloqueado — sem voz, comandos ou controle remoto — até reconhecer um rosto cadastrado ou receber o PIN. Ele bloqueia ao iniciar e quando você se afasta. Uma foto pode enganar o reconhecimento facial; isso ajuda contra acessos casuais, mas não é uma proteção forte.',
    'Live CPU / RAM / GPU, git, and “explain the error in my clipboard”.': 'Uso de CPU, RAM e GPU em tempo real, Git e “explique o erro na área de transferência”.',
    'No devices yet.\nPress “Scan network” to find Shelly, Tasmota and WLED devices,\nor “Add device” for lights, plugs, cameras and PCs.': 'Ainda não há dispositivos.\nSelecione “Buscar na rede” para localizar Shelly, Tasmota e WLED,\nou “Adicionar dispositivo” para incluir lâmpadas, tomadas, câmeras e computadores.',
    'Starts on your drives (C: first) · pinch-tap a folder to go in, a picture to enlarge it · let go while moving = throw · claw = pull every card to your palm · two hands zoom a picture · hold a fist = back · Esc or ✕ to leave. Say “open hand space”.': 'Começa nas unidades (C: primeiro) · faça uma pinça para abrir uma pasta ou ampliar uma imagem · solte enquanto move para arremessar · faça uma garra para puxar os cartões à palma da mão · use as duas mãos para ampliar uma imagem · feche a mão para voltar · Esc ou ✕ para sair. Diga “abrir Espaço Gestual”.',
    'To place a call, say “Call <name or number>” or use Call on a notification.': 'Para ligar, diga “Ligar para <nome ou número>” ou use a opção Ligar em uma notificação.',
    'Transparent, always on top, never takes the mouse. Voice: “start a Roshan timer, 8 minutes, repeating”, “tip: rotate to B”, “coach me every 5 minutes”, “start an aim warm-up”, “save my keybinds: Q dash, E heal”.': 'Transparente, sempre no topo e sem capturar o mouse. Comandos de voz: “iniciar cronômetro Roshan por 8 minutos, repetindo”, “dica: girar para B”, “me orientar a cada 5 minutos”, “iniciar aquecimento de mira” e “salvar atalhos: Q esquiva, E cura”.',
    'Up next': 'A seguir',
    'Uses your webcam while on. Everything is processed on this computer; nothing is recorded or sent.': 'Usa a webcam quando ativado. Tudo é processado neste computador; nada é gravado nem enviado.',
    'Uses your webcam while on. Only numeric face fingerprints are stored on this PC — no photos, nothing uploaded. The first start downloads ~37 MB of models.': 'Usa a webcam quando ativado. Este computador armazena apenas assinaturas numéricas dos rostos — sem fotos ou envios. Na primeira inicialização, baixa cerca de 37 MB em modelos.',
    'related videos — click to play': 'vídeos relacionados — clique para reproduzir',
    '⏻  All off': '⏻  Desligar tudo',
    '⏻  Wake': '⏻  Despertar',
    '✋  Open Hand Space': '✋  Abrir Espaço Gestual',
    '+  Add device': '+  Adicionar dispositivo',
    '+  New card': '+  Novo cartão',
    '📁 Send file to phone…': '📁 Enviar arquivo para o celular…',
    '📷  Snapshot': '📷  Captura rápida',
    '🔍  Scan network': '🔍  Buscar na rede',
}


def traduzir(texto) -> str:
    """Traduz uma expressão conhecida e mantém intactos textos dinâmicos."""
    valor = str(texto or "")
    if valor in TRADUCOES:
        return TRADUCOES[valor]
    if valor.startswith("Fullscreen"):
        return valor.replace("Fullscreen", "Tela cheia", 1)
    if valor.startswith("Auto-start "):
        return valor.replace("Auto-start", "Iniciar automaticamente", 1)
    if valor.startswith("GPU acceleration "):
        return valor.replace("GPU acceleration", "Aceleração da GPU", 1)
    if valor.startswith("GPU hologram renderer "):
        return valor.replace("GPU hologram renderer", "Renderizador holográfico da GPU", 1)
    return valor


def _traduzir_widget(widget) -> None:
    try:
        if isinstance(widget, QLabel):
            widget.setText(traduzir(widget.text()))
        elif isinstance(widget, QAbstractButton):
            widget.setText(traduzir(widget.text()))
        elif isinstance(widget, QGroupBox):
            widget.setTitle(traduzir(widget.title()))
        if isinstance(widget, QWidget) and widget.toolTip():
            widget.setToolTip(traduzir(widget.toolTip()))
        if isinstance(widget, QLineEdit) and widget.placeholderText():
            widget.setPlaceholderText(traduzir(widget.placeholderText()))
        if isinstance(widget, QComboBox):
            for indice in range(widget.count()):
                widget.setItemText(indice, traduzir(widget.itemText(indice)))
        if isinstance(widget, QTabWidget):
            for indice in range(widget.count()):
                widget.setTabText(indice, traduzir(widget.tabText(indice)))
    except (RuntimeError, AttributeError):
        pass


class _FiltroDeTraducao(QObject):
    def eventFilter(self, observado, evento):
        if evento.type() in (QEvent.Type.ChildAdded, QEvent.Type.ChildPolished):
            try:
                filho = evento.child()
                if isinstance(filho, QWidget):
                    _traduzir_widget(filho)
            except (AttributeError, RuntimeError):
                pass
        return False


def instalar_traducoes() -> None:
    """Aplica o glossário a widgets que já existem e aos criados depois."""
    app = QApplication.instance()
    if app is None:
        return
    if getattr(app, "_filtro_traducao_jarvis", None) is None:
        filtro = _FiltroDeTraducao(app)
        app._filtro_traducao_jarvis = filtro
        app.installEventFilter(filtro)
    if not getattr(QLabel, "_jarvis_ptbr", False):
        original = QLabel.setText
        QLabel.setText = lambda self, texto, _original=original: _original(self, traduzir(texto))
        QLabel._jarvis_ptbr = True
    if not getattr(QAbstractButton, "_jarvis_ptbr", False):
        original = QAbstractButton.setText
        QAbstractButton.setText = lambda self, texto, _original=original: _original(self, traduzir(texto))
        QAbstractButton._jarvis_ptbr = True
    if not getattr(QWidget, "_jarvis_ptbr_tooltip", False):
        original = QWidget.setToolTip
        QWidget.setToolTip = lambda self, texto, _original=original: _original(self, traduzir(texto))
        QWidget._jarvis_ptbr_tooltip = True
    if not getattr(QLineEdit, "_jarvis_ptbr_placeholder", False):
        original = QLineEdit.setPlaceholderText
        QLineEdit.setPlaceholderText = lambda self, texto, _original=original: _original(self, traduzir(texto))
        QLineEdit._jarvis_ptbr_placeholder = True
    if not getattr(QTabWidget, "_jarvis_ptbr_tabs", False):
        original = QTabWidget.setTabText
        QTabWidget.setTabText = lambda self, indice, texto, _original=original: _original(self, indice, traduzir(texto))
        QTabWidget._jarvis_ptbr_tabs = True
    for widget in app.allWidgets():
        _traduzir_widget(widget)
