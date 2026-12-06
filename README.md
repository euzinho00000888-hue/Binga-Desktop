# Binga Desktop 🎀

Port em **Python** da Binga (a amiga virtual flutuante, zoeira e falante) do Android pro computador.
Mesma personalidade, mesmos sprites, mesmos comandos — mas a voz agora é do **edge-tts**
(vozes neurais da Microsoft), sem TTS da IA.

## Instalar e rodar

```bash
pip install -r requirements.txt
python main.py            # abre a janela de configuração
python main.py --start    # já ativa a Binga (se a chave já estiver salva)
```

Atalhos: `run.bat` (Windows) e `./run.sh` (Linux/macOS).

Python 3.9+. Na primeira vez: escolha a IA (Gemini / OpenRouter / OpenAI), cole a API key e clique em **ATIVAR BINGA**.

## Como usa (igual ao app)

| No celular            | No computador                                                      |
|-----------------------|--------------------------------------------------------------------|
| Tocar nela            | **Clicar** nela: ela ouve → manda pra IA → responde falando         |
| Tocar de novo ouvindo | Clicar de novo = "terminei de falar"                               |
| Arrastar              | **Arrastar** com o mouse (às vezes ela reage quando solta)          |
| Segurar 0,7 s         | **Segurar** 0,7 s abre as configurações                            |
| Notificação "Parar"   | **Ícone da bandeja** (Configurar / Falar / Parar) ou botão direito nela |
| Escuta contínua       | Igual (opção na configuração)                                      |

Tudo que funcionava sem gastar IA continua: **"que horas são"**, **"que dia é hoje"**, **"quanto tá a bateria"**,
**"me avisa em 5 minutos"** (5 s a 6 h), aviso de **bateria fraca** (notebooks), reações ao ser solta,
cumprimento por hora do dia, nome/tratamento (amigo/amiga/neutro) e **puxar assunto sozinha** (opcional).

## O que mudou do Android pro PC

- **Voz**: edge-tts (`pt-BR-FranciscaNeural` por padrão; dá pra trocar por Thalita, Antônio…).
  Tom (Hz) e velocidade (%) ajustáveis. Precisa de internet. A voz toca via `pygame`.
- **Microfone**: `SpeechRecognition` (reconhecimento do Google, pt-BR) com detecção de silêncio própria.
  Dá pra escolher o dispositivo de entrada. Não mostra texto parcial enquanto você fala.
- **Comentar a tela** (opcional, raro, a cada ~10–25 min): no lugar do serviço de acessibilidade,
  ela lê a **janela ativa**. Windows: título + texto visível se `uiautomation` estiver instalado
  (ignora campos de senha e de digitação); Linux (`xdotool`) e macOS: só título e nome do app.
  Ignora o próprio app, gerenciadores de senha e janelas de banco. Use "Testar comentário agora".
- **Extras de desktop**: controle de **tamanho** dela e opção de **passear só embaixo** da tela.
- **Sem permissões do Android**: não precisa de "sobrepor a outros apps" nem de serviço de primeiro plano.

## Arquivos

- `main.py` – ponto de entrada.
- `binga/app.py` – cérebro (passeio, animação, balão, conversa, voz, mic, extras) = `BingaService.java`.
- `binga/llm.py` – chamadas HTTP pra Gemini / OpenRouter / OpenAI = `LlmClient.java` (sem a parte de TTS).
- `binga/speech_out.py` – edge-tts + pygame.  `binga/speech_in.py` – microfone.
- `binga/commands.py` – hora, data, bateria, timer.  `binga/screen_reader.py` – janela ativa.
- `binga/widgets.py` – janela da Binga e balão.  `binga/settings_dialog.py` – configurações.
- `assets/` – os 4 sprites originais (parada, falando, + piscando) e o ícone.

Modelos padrão: `gemini-2.5-flash`, `openai/gpt-4o-mini` (OpenRouter), `gpt-4o-mini` (OpenAI).
A configuração (incluindo as chaves) fica em `%APPDATA%\Binga\config.json` (Windows),
`~/Library/Application Support/Binga/` (macOS) ou `~/.config/Binga/` (Linux).

## Problemas comuns

- **`PyAudio` não instala**: Windows `pip install pipwin && pipwin install pyaudio` (ou use uma versão
  recente do Python, que já tem wheel); Linux `sudo apt install portaudio19-dev python3-dev`;
  macOS `brew install portaudio`.
- **macOS**: libere o microfone pro Terminal/Python em Ajustes > Privacidade.
- **Linux/Wayland**: transparência e "sempre no topo" podem falhar. Rode com `QT_QPA_PLATFORM=xcb python main.py`.
- **Sem voz**: o edge-tts precisa de internet; sem ela a Binga responde só no balão.
- **Dependência do microfone/voz faltando**: a janela de configuração avisa o que instalar.

## Testes

`python tests/test_logic.py` roda os testes da lógica (comandos, timer, IA simulada, config) sem Qt nem internet.
