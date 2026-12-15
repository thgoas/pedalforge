# PedalForge

By **Eroaldo Jr** · YouTube: [PedalForge Lab](https://www.youtube.com/@PedalForgeLab)

[English](#english) · [Português](#português)

---

## English

**Unofficial** tools to study and modify the firmware of Zoom G-series multi-effects pedals.

| Pedal | Status |
|---|---|
| **G3** (classic, firmware 2.10) | Working: a **CabIR** effect (cabinet IR, 1024-tap FIR, 5 IRs) replaces the Bomber effect. Flashed and tested on a real unit. Optional **unlocked processing**: the DSP at 372 MHz (the G5's clock) instead of 300, DSP limit 260 instead of 210. See [`g3/`](g3/README.md). |
| **G5** (firmware 1.20) | Working: the same **CabIR** in place of Bomber, with up to **14 IRs**, and IRs in place of CABs; **NAM** (A2 Lite) and CabIR (4 IRs) together, each in place of an effect you choose (Bomber, Z-Organ or MonoSynth). Flashed and tested on a real unit. See [`g5/`](g5/README.md). |

**MIDI control:** [`midi/`](midi/README.md) switches effects, knobs and patches of a G3 from the PC over USB.

**The easy way:** the **PedalForge** program edits the patches of the G3 and, since 2.2, the G5 from the PC (live, over USB) and builds CabIR with your own IRs and sends it to the pedal. It recognizes the G3 or the G5. The program is in [`app/`](app/); its firmware engine is in [`loader/`](loader/README.md). The old 1.x window (**Loader Zoom**) was removed; 1.x installs still update to the current version by themselves.

### Installation

You need a Windows PC (or a Mac, see [macOS](#macos)), a USB cable for the pedal, and some cabinet IRs in `.wav` format.

1. **The program**, in one of two ways:
   - **Installer (recommended):** download `PedalForge-<version>-setup.exe` from [Releases](https://github.com/jrgomessep/pedalforge/releases/latest) and run it. It installs for your Windows user only (no administrator), in `%LOCALAPPDATA%\Programs\PedalForge`, with Start menu and (optional) desktop shortcuts, and appears in Windows' installed apps for uninstalling (your settings and backups are kept). The app's own **Atualizar** keeps working there. The first time, Windows may show "Windows protected your PC" (the installer is not digitally signed): click **More info → Run anyway**.
   - **Portable:** download `PedalForge-<version>-win64.zip` from [Releases](https://github.com/jrgomessep/pedalforge/releases/latest) and extract it to a folder of yours (for example `Documents\PedalForge`; avoid folders that need administrator rights, like `C:\Program Files`). Nothing else to install. The `.zip` contains no Zoom files. The `.exe` is not digitally signed, so the first time Windows may show "Windows protected your PC": click **More info → Run anyway**. The `.sha256` file next to the `.zip` lets you check the download.
   - **From the source code:** install **Python 3.12 or newer** from [python.org](https://www.python.org/downloads/windows/) with the default options (they include the `py` launcher), then download this project as a ZIP (Code → Download ZIP) or clone it with `git clone`, again outside folders that need administrator rights. The first time you open `PedalForge.bat`, it creates the project's Python environment (`.venv`) and installs the dependencies (`requirements.txt`): this needs internet and takes a minute or two.
2. **Zoom's official updater** (only to flash IRs; the patch editor does not need it): download it from Zoom's website and keep the `.exe` anywhere on the PC:
   - G3: `Zoom G3v2 G3X System v2.10 Updater.exe`
   - G5: `Zoom G5 System v1.20 Updater.exe`
3. **Back up the flash** before your first flash ([G3](g3/docs/hardware/backup-flash.md), [G5](g5/docs/hardware/backup-flash.md)).

**New versions:** when PedalForge opens, it asks GitHub whether there is a newer release (nothing about you is sent; turn it off in **Configurações**). If there is, **Configurações → Geral** shows **Atualizar para X**: it downloads the new version, checks its SHA-256, closes PedalForge and opens it again already updated (the old version is kept until the new one opens, and is put back if anything fails). It needs the program in a folder you can write to; otherwise (e.g. `C:\Program Files`) the button is **Baixar...**: extract the new `.zip` over the old folder. 1.x loaders update to 2.x by themselves too. Your settings are kept in `%APPDATA%\pedalforge`, patch backups in `Documents\PedalForge\Backups` (or the folder you choose).

### macOS

The patch editor (live, over USB) and building and flashing CabIR and NAM images also work on a Mac (tested with a G5). Flash over USB (the default in **Configurações**): Zoom's official updater is a Windows program. Keep the official updater's `.exe` anyway: the images are built from the firmware inside it.

- **The app (Apple silicon):** download `PedalForge-<version>-macos-arm64.zip` from Releases, extract it and drag `PedalForge.app` to Applications. It is not signed by Apple, so the first time macOS refuses to open it: go to **System Settings → Privacy & Security** and click **Open Anyway**. On macOS the app does not update itself; **Configurações** links to the new release.
- **From the source code:** install **Python 3.12 or newer** (from [python.org](https://www.python.org/downloads/macos/) or Homebrew), download or clone this project, and in its folder run:

  ```
  python3 -m venv .venv
  .venv/bin/pip install -r requirements.txt
  .venv/bin/python -m app
  ```

Settings are kept in `~/Library/Application Support/pedalforge`.

### Usage

1. Open **`PedalForge.exe`** (in the `Loader Zoom` folder of the `.zip`; from the source code, **`PedalForge.bat`**) and pick your pedal. The program is in Portuguese.
2. **Patches** (G3): the pedal goes into editor mode and the patch on it shows up as a pedalboard.
   - Click a pedal to edit its knobs (mouse wheel turns them), its footswitch turns it on and off, drag it to another place to swap; the library on the right changes the effect. With **Mudanças tocam na hora** (on by default) every change plays on the pedal at once.
   - **Salvar no pedal** stores the patch. **Salvar automaticamente** (on by default): leaving an edited patch, in the program or on the pedal's footswitch, keeps the changes; off, the program asks.
   - The list on the left numbers the patches as the pedal does (A0..J9). Drag a patch between two others to move it, onto another to swap them, with Ctrl to copy it over. Right click (or Ctrl+C / Ctrl+V / Del) copies, pastes and deletes patches and pedals. Every write to the pedal's memory is backed up first; **Backup de todos os patches...** and **Restaurar backup...** save and restore all 100.
   - **Criar timbre com IA** (G3 and G5): describe your gear once (guitar, pickups, where the pedal goes: an amp's input, its effects return, a flat speaker or headphones) and the sound you want. **Gerar timbre** copies the request to paste into the AI chat you already use (Claude, ChatGPT, Gemini...), at no extra cost; paste the answer back and the patch it proposes is checked against the effects your image has (NAM and CabIR included) and the DSP limit, then plays at once as a preview. If the answer has a mistake, PedalForge copies a correction request for the same chat. Adjust it in words ("less bass", "remove the delay"), go back to any earlier version, then **Usar este timbre** (saved with **Salvar no pedal**, as always) or **Descartar** (the patch comes back as it was). When a NAM capture or cabinet IR would get closer to the tone, an alert says which one (once per tone; **Configurações → Assistente de IA** turns it off). Made and tested with Claude. Only text goes in the request: the effect list, your gear and the sound you want.
   - **TONE3000** (Powered by [TONE3000](https://www.tone3000.com)): **Procurar no TONE3000** on the NAM and CabIR pages opens TONE3000's own picker in your browser; sign in with your TONE3000 account (free), pick a NAM capture or cabinet IRs and PedalForge downloads them for you (for NAM, the A2 Lite version, the one the pedal runs; a capture without it is refused with a clear message). Files go to `Documents\PedalForge\TONE3000\<creator> - <tone>`, with the tone's creator and licence, shown under the capture or IR with links. You only sign in the first time, in the browser, with your e-mail and a code TONE3000 sends to it; PedalForge never sees or keeps your sign-in, and you need no API key. Only what you pick is downloaded. **Baixados** lists what you already downloaded, to use again with no internet or to delete (files in use in the image are kept). **Tirar captura** takes the capture out of the image, and can delete a TONE3000 download. The tone assistant's NAM/IR tip has the same button.
3. **Firmware**: point **Configurações** to Zoom's official updater, then:
   - **CabIR**: **Adicionar IRs...** and choose your `.wav` files; each one gets a position on the CabIR **IR** knob, a 3-line name for the display, its taps (1024 sounds most like the IR; 512 or 256 take less space) and channel. The bar shows the space left: the G3 takes 4 IRs of 1024 taps (+1 of 512), the G5 takes 14.
   - **IR no lugar de um CAB**: replaces any of the amps' 22 cabinets with an approximation of an IR (no new effect).
   - **G3, unlocked processing** (optional, off by default; **Configurações → Gravação do firmware → Liberar o processamento da G3**): the G3 images PedalForge builds run the DSP at **372 MHz**, the clock the G5 runs the same chip at, instead of the 300 MHz of Zoom's firmware. The pedal then accepts effects up to a sum of **260** instead of 210, and the editor counts 260. Tested on a G3 (07–08/12/2026) with NAM + 5 IRs and with CabIR: chains up to 259.57 played clean. With it on, CabIR takes 4 IRs of 1024 taps (the 512-tap fifth leaves no room for it). Before flashing, PedalForge lists the pedal effects the image replaces.
   - **Gerar imagem**, put the pedal in update mode and **Gravar**: PedalForge writes over USB by itself (Zoom's updater does not open), block by block, and checks each one. G3: with the power off, hold both PATCH SELECT (▼ ▲) and plug in the USB cable; G5: with the power off and USB connected, hold foot switches **1 and 2** and turn the power on. It writes nothing if the pedal is not the one the image was built for.
4. On the pedal, the **CabIR** effect takes Bomber's place. The **IR** knob picks the IR, and the other knobs are HPF, LPF and Level.

To go back to the original firmware, use **Voltar ao firmware original** on the Firmware page, or Zoom's official updater with the pedal in update mode (if that fails, see [`recovery/`](recovery/README.md)).

### Possible future features

Ideas we plan to try. None of them is promised: each one depends on what the firmware and the DSP of each pedal allow.

- **CabIR on the G1 FOUR / G1X FOUR, G3n and G5n:** bring the CabIR effect to Zoom's newer pedals. They use a different firmware, so the study starts from scratch (updater format, effect structure, space in the flash).
- **NAM captures:** try to load [Neural Amp Modeler](https://www.neuralampmodeler.com/) captures (amps and pedals) on the pedal. The first step is finding out whether the pedal's DSP has enough processing power and memory to run a model, even a reduced one. **In progress on the G3:** a test image with one A2 Lite capture, not flashed yet ([`g3/nam/`](g3/nam/README.md)).

### What is (and is not) here

- **Included:** analysis scripts, the CabIR source code and the tools that build a modified image **from the official updater you download yourself**.
- **Not included:** Zoom firmware, updaters, flash dumps or prebuilt images, and no third-party IRs. Everyone uses their own files (see `.gitignore`). The release `.zip` follows the same rule.
- **Making a release:** see [`RELEASING.md`](RELEASING.md).

### Warning

Modifying firmware can brick your pedal. Use at your own risk. The G3's **unlocked processing** runs its DSP (a TMS320C6745, rated by TI up to 375 MHz) at 372 MHz instead of Zoom's 300: within the chip's datasheet, but not what Zoom ships, and tested on one pedal so far. Before flashing anything, back up the flash chip (e.g. with a CH341A programmer) and make sure you know how to return to the original firmware through update mode. Step by step, including CH341A recovery: [`recovery/`](recovery/README.md).

"Zoom" is a trademark of Zoom Corporation. This project is not affiliated with, endorsed by or supported by Zoom Corporation.

### Author

PedalForge is made by **Eroaldo Jr**. Videos, tutorials and tests on the YouTube channel **[PedalForge Lab](https://www.youtube.com/@PedalForgeLab)**.

### Credits and licence

The CabIR idea and parts of the tooling come from [ZoomMultistompZDL](https://github.com/themanro/ZoomMultistompZDL) by Roman Rusinov (MIT). Details in [`THIRD_PARTY.md`](THIRD_PARTY.md). NAM captures and IRs from [TONE3000](https://www.tone3000.com) belong to their creators, under the licence each one chose; the TONE3000 name and logo belong to TONE3000 and are used as their API guidelines ask.

This project is released under the MIT licence ([`LICENSE`](LICENSE)). Developed with the help of Claude (Anthropic).

---

## Português

Ferramentas **não oficiais** para estudar e modificar o firmware de pedaleiras Zoom da série G.

| Pedal | Estado |
|---|---|
| **G3** (clássica, firmware 2.10) | Funcionando: efeito **CabIR** (IR de gabinete, FIR de 1024 pontos, 5 IRs) no lugar do Bomber. Gravado e testado num pedal real. **Processamento liberado** opcional: o DSP a 372 MHz (o clock da G5) em vez de 300, limite de DSP 260 em vez de 210. Ver [`g3/`](g3/README.pt-BR.md). |
| **G5** (firmware 1.20) | Funcionando: o mesmo **CabIR** no lugar do Bomber, com até **14 IRs**, e IRs no lugar de CABs; **NAM** (A2 Lite) e CabIR (4 IRs) juntos, cada um no lugar de um efeito que você escolhe (Bomber, Z-Organ ou MonoSynth). Gravado e testado num pedal real. Ver [`g5/`](g5/README.md#português). |

**Controle por MIDI:** [`midi/`](midi/README.pt-BR.md) liga e desliga efeitos, mexe em knobs e troca patches da G3 pelo PC, via USB.

**O jeito fácil:** o programa **PedalForge** edita os patches da G3 e, desde a 2.2, da G5 pelo PC (ao vivo, pela USB) e monta o CabIR com os seus IRs e envia para a pedaleira. Ele reconhece a G3 ou a G5. O programa está em [`app/`](app/); o motor do firmware está em [`loader/`](loader/README.pt-BR.md). A janela antiga da 1.x (**Loader Zoom**) foi removida; as instalações 1.x continuam se atualizando sozinhas para a versão atual.

### Instalação

Você precisa de um PC com Windows (ou um Mac, veja [macOS](#macos-1)), um cabo USB para a pedaleira e alguns IRs de gabinete em `.wav`.

1. **O programa**, de um destes dois jeitos:
   - **Instalador (recomendado):** baixe o `PedalForge-<versão>-setup.exe` em [Releases](https://github.com/jrgomessep/pedalforge/releases/latest) e execute. Ele instala só para o seu usuário do Windows (sem administrador), em `%LOCALAPPDATA%\Programs\PedalForge`, com atalho no menu Iniciar e (se quiser) na área de trabalho, e aparece em Aplicativos instalados para desinstalar (as suas configurações e backups ficam). O **Atualizar** do próprio app continua funcionando. Na primeira vez o Windows pode mostrar "O Windows protegeu o computador" (o instalador não tem assinatura digital): clique em **Mais informações → Executar assim mesmo**.
   - **Portátil:** baixe o `PedalForge-<versão>-win64.zip` em [Releases](https://github.com/jrgomessep/pedalforge/releases/latest) e extraia numa pasta sua (por exemplo `Documentos\PedalForge`; evite pastas que pedem administrador, como `C:\Program Files`). Não há mais nada para instalar. O `.zip` não tem nenhum arquivo da Zoom. O `.exe` não tem assinatura digital, então na primeira vez o Windows pode mostrar "O Windows protegeu o computador": clique em **Mais informações → Executar assim mesmo**. O arquivo `.sha256` ao lado do `.zip` serve para conferir o download.
   - **Pelo código-fonte:** instale o **Python 3.12 ou mais novo** pelo [python.org](https://www.python.org/downloads/windows/) com as opções padrão (elas incluem o `py`) e baixe este projeto como ZIP (Code → Download ZIP) ou clone com `git clone`, também fora de pastas que pedem administrador. Na primeira vez que você abre o `PedalForge.bat`, ele cria o ambiente Python do projeto (`.venv`) e instala as dependências (`requirements.txt`): isso precisa de internet e leva um ou dois minutos.
2. **Updater oficial da Zoom** (só para gravar IRs; o editor de patches não precisa dele): baixe no site da Zoom e guarde o `.exe` em qualquer lugar do PC:
   - G3: `Zoom G3v2 G3X System v2.10 Updater.exe`
   - G5: `Zoom G5 System v1.20 Updater.exe`
3. **Faça o backup da flash** antes da primeira gravação ([G3](g3/docs/hardware/backup-flash.pt-BR.md), [G5](g5/docs/hardware/backup-flash.pt-BR.md)).

**Versões novas:** ao abrir, o PedalForge pergunta ao GitHub se existe uma release mais nova (nada sobre você é enviado; dá para desligar em **Configurações**). Se existir, **Configurações → Geral** mostra **Atualizar para X**: ele baixa a versão nova, confere o SHA-256, fecha e abre de novo já atualizado (a versão antiga fica guardada até a nova abrir e volta se algo falhar). Isso precisa do programa numa pasta em que você pode gravar; se não (por exemplo `C:\Program Files`), o botão vira **Baixar...**: extraia o `.zip` novo por cima da pasta antiga. Os loaders 1.x também se atualizam sozinhos para a 2.x. As suas configurações ficam em `%APPDATA%\pedalforge` e os backups de patches em `Documentos\PedalForge\Backups` (ou na pasta que você escolher).

### macOS

O editor de patches (ao vivo, pela USB) e a montagem e a gravação das imagens com CabIR e NAM também funcionam no Mac (testado com uma G5). Grave pela USB (o padrão em **Configurações**): o updater oficial da Zoom é um programa de Windows. Guarde o `.exe` do updater oficial mesmo assim: as imagens são montadas a partir do firmware que está dentro dele.

- **O app (Apple silicon):** baixe o `PedalForge-<versão>-macos-arm64.zip` em Releases, extraia e arraste o `PedalForge.app` para Aplicativos. Ele não é assinado pela Apple, então na primeira vez o macOS se recusa a abrir: vá em **Ajustes do Sistema → Privacidade e Segurança** e clique em **Abrir Mesmo Assim**. No macOS o app não se atualiza sozinho; **Configurações** mostra o link da nova release.
- **Pelo código-fonte:** instale o **Python 3.12 ou mais novo** (pelo [python.org](https://www.python.org/downloads/macos/) ou pelo Homebrew), baixe ou clone este projeto e, na pasta dele, rode:

  ```
  python3 -m venv .venv
  .venv/bin/pip install -r requirements.txt
  .venv/bin/python -m app
  ```

As configurações ficam em `~/Library/Application Support/pedalforge`.

### Uso

1. Abra o **`PedalForge.exe`** (na pasta `Loader Zoom` do `.zip`; pelo código-fonte, o **`PedalForge.bat`**) e escolha a sua pedaleira.
2. **Patches** (G3): a pedaleira entra no modo editor e o patch dela aparece como um pedalboard.
   - Clique num pedal para mexer nos knobs (a roda do mouse gira), o footswitch dele liga e desliga, arraste para outro lugar para trocar; a biblioteca à direita troca o efeito. Com **Mudanças tocam na hora** (ligado de fábrica) cada mudança toca na hora na pedaleira.
   - **Salvar no pedal** grava o patch. **Salvar automaticamente** (ligado de fábrica): ao sair de um patch editado, pelo programa ou pela chave da pedaleira, as mudanças ficam gravadas; desligado, o programa pergunta.
   - A lista à esquerda numera os patches como a pedaleira (A0..J9). Arraste um patch entre dois outros para mudar a posição, em cima de outro para trocar os dois de lugar, com Ctrl para copiar por cima. O botão direito (ou Ctrl+C / Ctrl+V / Del) copia, cola e apaga patches e pedais. Toda gravação na memória da pedaleira tem backup antes; **Backup de todos os patches...** e **Restaurar backup...** guardam e restauram os 100.
   - **Criar timbre com IA** (G3 e G5): descreva uma vez o seu equipamento (guitarra, captadores, para onde a pedaleira vai: entrada de um amp, retorno de efeitos, caixa flat ou fone) e o som que você quer. **Gerar timbre** copia o pedido para colar no chat de IA que você já usa (Claude, ChatGPT, Gemini...), sem custo extra; cole a resposta de volta e o patch proposto é conferido com os efeitos que a sua imagem tem (NAM e CabIR incluídos) e com o limite de DSP, e já toca como prévia. Se a resposta vier com algum erro, o PedalForge copia um pedido de correção para a mesma conversa. Ajuste com palavras ("menos grave", "tira o delay"), volte a qualquer versão anterior e então **Usar este timbre** (gravado com **Salvar no pedal**, como sempre) ou **Descartar** (o patch volta como estava). Quando uma captura NAM ou um IR de caixa chegaria mais perto do timbre, um aviso diz qual (uma vez por timbre; dá para desligar em **Configurações → Assistente de IA**). Feito e testado com o Claude. Só texto vai no pedido: a lista de efeitos, o seu equipamento e o som que você quer.
   - **TONE3000** (Powered by [TONE3000](https://www.tone3000.com)): **Procurar no TONE3000**, nas páginas NAM e CabIR, abre o seletor do próprio TONE3000 no seu navegador; entre com a sua conta do TONE3000 (grátis), escolha uma captura NAM ou IRs de caixa e o PedalForge baixa para você (no NAM, a versão A2 Lite, a que a pedaleira roda; uma captura sem ela é recusada com uma mensagem clara). Os arquivos vão para `Documentos\PedalForge\TONE3000\<criador> - <tom>`, com o criador e a licença do tom, mostrados embaixo da captura ou do IR, com links. Você só entra na primeira vez, no navegador, com o seu e-mail e um código que o TONE3000 manda para ele; o PedalForge nunca vê nem guarda o seu login, e você não precisa de chave de API. Só é baixado o que você escolhe. **Baixados** lista o que você já baixou, para usar de novo sem internet ou apagar (arquivos em uso na imagem não são apagados). **Tirar captura** tira a captura da imagem e pode apagar um download do TONE3000. A dica de NAM/IR do assistente de timbres tem o mesmo botão.
3. **Firmware**: indique o updater oficial da Zoom em **Configurações** e então:
   - **CabIR**: **Adicionar IRs...** e escolha os seus `.wav`; cada um ganha uma posição no knob **IR** do CabIR, um nome de 3 linhas para o display, os pontos (1024 fica mais parecido com o IR; 512 ou 256 ocupam menos) e o canal. A barra mostra o espaço que sobra: a G3 cabe 4 IRs de 1024 pontos (+1 de 512) e a G5 cabe 14.
   - **IR no lugar de um CAB**: troca qualquer um dos 22 gabinetes dos amps por uma aproximação de um IR (sem efeito novo).
   - **G3, processamento liberado** (opcional, desligado de fábrica; **Configurações → Gravação do firmware → Liberar o processamento da G3**): as imagens da G3 geradas pelo PedalForge põem o DSP a **372 MHz**, o clock com que a G5 roda o mesmo chip, em vez dos 300 MHz do firmware da Zoom. A pedaleira passa a aceitar efeitos até a soma **260** em vez de 210, e o editor conta com 260. Testado numa G3 (07–08/12/2026) com NAM + 5 IRs e com o CabIR: cadeias até 259,57 tocaram limpo. Ligado, o CabIR cabe 4 IRs de 1024 pontos (o quinto, de 512, não deixa espaço). Antes de gravar, o PedalForge lista os efeitos da pedaleira que a imagem substitui.
   - **Gerar imagem**, coloque a pedaleira em modo de atualização e **Gravar**: o PedalForge grava pela USB sozinho (o updater da Zoom não abre), bloco a bloco, e confere cada um. G3: com ela desligada, segure os dois PATCH SELECT (▼ ▲) e ligue o cabo USB; G5: com ela desligada e o USB conectado, segure os footswitches **1 e 2** e ligue. Ele não grava nada se a pedaleira não for a da imagem.
4. Na pedaleira, o efeito **CabIR** fica no lugar do Bomber. O knob **IR** escolhe o IR, e os outros knobs são HPF, LPF e Level.

Para voltar ao firmware original, use **Voltar ao firmware original** na página Firmware, ou o updater oficial da Zoom com a pedaleira em modo de atualização (se não der certo, veja [`recovery/`](recovery/README.pt-BR.md)).

### Possíveis recursos futuros

Ideias que pretendemos tentar. Nenhuma delas é garantida: cada uma depende do que o firmware e o DSP de cada pedaleira permitem.

- **CabIR na G1 FOUR / G1X FOUR, G3n e G5n:** levar o efeito CabIR para as pedaleiras mais novas da Zoom. Elas usam outro firmware, então o estudo começa do zero (formato do updater, estrutura dos efeitos, espaço na flash).
- **Capturas NAM:** tentar carregar capturas do [Neural Amp Modeler](https://www.neuralampmodeler.com/) (amps e pedais) na pedaleira. O primeiro passo é descobrir se o DSP da pedaleira tem processamento e memória para rodar um modelo, mesmo que reduzido. **Em andamento na G3:** uma imagem de teste com uma captura A2 Lite, ainda não gravada ([`g3/nam/`](g3/nam/README.pt-BR.md)).

### O que este repositório tem (e o que não tem)

- **Tem:** scripts de análise, o código do CabIR e as ferramentas que montam uma imagem modificada **a partir do updater oficial que você baixa**.
- **Não tem:** firmware, updaters, dumps ou imagens prontas da Zoom, nem IRs de terceiros. Cada pessoa usa os próprios arquivos (ver `.gitignore`). O `.zip` da release segue a mesma regra.
- **Gerar uma release:** ver [`RELEASING.md`](RELEASING.md#português).

### Aviso

Modificar firmware pode deixar o pedal inutilizável. Use por sua conta e risco. O **processamento liberado** da G3 roda o DSP dela (um TMS320C6745, especificado pela TI até 375 MHz) a 372 MHz em vez dos 300 da Zoom: dentro da especificação do chip, mas não é o que a Zoom entrega, e por enquanto foi testado numa pedaleira só. Antes de qualquer gravação, faça um backup da flash (por exemplo com um programador CH341A) e saiba como voltar ao firmware original pelo modo de atualização. Passo a passo, incluindo a recuperação com CH341A: [`recovery/`](recovery/README.pt-BR.md).

"Zoom" é marca da Zoom Corporation. Este projeto não tem relação com a Zoom, nem aprovação ou suporte dela.

### Autor

O PedalForge é feito por **Eroaldo Jr**. Vídeos, tutoriais e testes no canal do YouTube **[PedalForge Lab](https://www.youtube.com/@PedalForgeLab)**.

### Créditos e licença

A ideia do CabIR e partes das ferramentas vêm do [ZoomMultistompZDL](https://github.com/themanro/ZoomMultistompZDL), de Roman Rusinov (MIT). Detalhes em [`THIRD_PARTY.md`](THIRD_PARTY.md). As capturas NAM e os IRs do [TONE3000](https://www.tone3000.com) pertencem aos seus criadores, sob a licença que cada um escolheu; o nome e o logo do TONE3000 pertencem ao TONE3000 e são usados como as diretrizes da API deles pedem.

Este projeto usa a licença MIT ([`LICENSE`](LICENSE)). Desenvolvido com auxílio do Claude (Anthropic).
