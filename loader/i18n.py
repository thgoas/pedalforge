"""
i18n.py - interface language for the G3/G5 loader (Portuguese or English).

The Portuguese text is the key: t("texto {x}", x=1) returns it as is in Portuguese,
or the English entry from EN, formatted with the same fields. A missing entry falls
back to Portuguese, so nothing breaks; `python i18n.py` lists missing entries and
entries whose {fields} differ from the Portuguese.
"""
import locale
import subprocess
import sys

LANGUAGES = {"pt": "Português", "en": "English"}
LANG = "pt"


def system_language():
    """'pt' if Windows/the system is in Portuguese, otherwise 'en'."""
    try:
        import ctypes
        name = locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "")
    except Exception:                                            # noqa: BLE001
        name = (locale.getlocale()[0] or "")
        if name in ("", "C", "POSIX") and sys.platform == "darwin":   # an .app often starts without LANG
            try:
                name = subprocess.run(["defaults", "read", "-g", "AppleLocale"], capture_output=True,
                                      text=True, timeout=2).stdout.strip()
            except Exception:                                    # noqa: BLE001
                name = ""
    return "pt" if name.lower().startswith(("pt", "portuguese")) else "en"


def define(lang):
    global LANG
    LANG = lang if lang in LANGUAGES else "pt"


def t(s, **kw):
    if LANG == "en":
        s = EN.get(s, s)
    return s.format(**kw) if kw else s


EN = {
    # --- G5: NAM and CabIR in chosen effects
    "o CabIR junto com o NAM precisa de IRs (página CabIR)": "CabIR beside the NAM needs IRs (CabIR page)",
    "no maximo {n} IRs no CabIR junto com o NAM": "at most {n} IRs in CabIR beside the NAM",
    "o NAM e o CabIR precisam ficar no lugar de efeitos diferentes": "NAM and CabIR must take different effects' places",
    "CabIR IR {k}: {filename}": "CabIR IR {k}: {filename}",
    "Edit&Share: o CabIR no lugar de outro efeito que não o Bomber não tem arquivos para ele":
        "Edit&Share: CabIR in place of an effect other than the Bomber has no files for it",
    # --- Zoom Edit&Share
    "Edit&Share não encontrado: se ele estiver instalado, use 'Instalar no Edit&Share...' "
    "para localizar a pasta":
        "Edit&Share not found: if it is installed, use 'Install in Edit&Share...' to locate its folder",
    "Edit&Share: já está com este banco de IRs": "Edit&Share: already has this IR bank",
    "Edit&Share: arquivos gerados; use 'Instalar no Edit&Share...' para ele mostrar estes IRs":
        "Edit&Share: files made; use 'Install in Edit&Share...' so it shows these IRs",
    "Edit&Share: arquivos não gerados ({error})": "Edit&Share: files not made ({error})",
    "Edit&Share: ainda não disponível para a {pedal}": "Edit&Share: not available for the {pedal} yet",
    # --- IR tab
    "Todos": "All",
    # --- tasks / project
    "Updater da Zoom": "Zoom updater",
    # --- pedals.Pedal.instructions (update mode)
    ("\n\nNa G3: POWER em OFF, segure os dois PATCH SELECT (▼ e ▲) e conecte o USB até aparecer "
     "'Ready for version update!'. Confira que a pedaleira conectada é a G3. Depois clique em Execute "
     "no updater que vai abrir."):
    ("\n\nOn the G3: POWER OFF, hold both PATCH SELECT buttons (▼ and ▲) and plug in USB until "
     "'Ready for version update!' appears. Make sure the connected pedal is the G3. Then click Execute "
     "in the updater that will open."),
    ("\n\nNa G5: com o POWER em OFF e o USB conectado, segure os pedais 1 e 2 e ligue o POWER até "
     "aparecer 'Ready for version update!'. O updater mostra 'ZOOM G3 Series' também para a G5: confira "
     "que a pedaleira conectada é a G5. Depois clique em Execute no updater que vai abrir."):
    ("\n\nOn the G5: with POWER OFF and USB connected, hold foot switches 1 and 2 and turn the POWER on "
     "until 'Ready for version update!' appears. The updater shows 'ZOOM G3 Series' for the G5 too: make "
     "sure the connected pedal is the G5. Then click Execute in the updater that will open."),
    "\n\nAbrir o updater agora?": "\n\nOpen the updater now?",
    # --- FlashDialog / zoom_usb (writing over USB without Zoom's updater)
    "\n\nGravar agora pela USB?": "\n\nWrite it now over USB?",
    "Enter para gravar (Ctrl+C cancela) ": "Enter to write (Ctrl+C cancels) ",
    "Gravação concluída! Quando o display mostrar \"Complete!\", desligue a pedaleira e ligue de novo.":
        "Write complete! When the display shows \"Complete!\", turn the pedal off and on again.",
    ("Com a fonte ligada, o POWER em OFF e o USB conectado, segure os pedais 1 e 2 e ligue o POWER. "
     "O display mostra 'Ready for version update!'."):
        ("With the AC adapter plugged in, POWER OFF and USB connected, hold foot switches 1 and 2 and turn the "
         "POWER on. The display shows 'Ready for version update!'."),
    ("Com o POWER em OFF, segure os dois PATCH SELECT (▼ e ▲) e conecte o USB. "
     "O display mostra 'Ready for version update!'."):
        ("With POWER OFF, hold both PATCH SELECT buttons (▼ and ▲) and plug in USB. "
         "The display shows 'Ready for version update!'."),
    "a pedaleira não apareceu na USB (nenhuma porta MIDI \"{name}\"). Portas: {ports}":
        "the pedal did not show up on USB (no MIDI port \"{name}\"). Ports: {ports}",
    "não abriu a saída MIDI (o Edit&Share ou o updater da Zoom estão abertos?)":
        "could not open the MIDI output (is Edit&Share or Zoom's updater open?)",
    "não abriu a entrada MIDI (o Edit&Share ou o updater da Zoom estão abertos?)":
        "could not open the MIDI input (is Edit&Share or Zoom's updater open?)",
    "falha ao enviar pela USB (cabo desconectado?)": "sending over USB failed (cable unplugged?)",
    "a MIDI do macOS não respondeu (erro {err}); feche e abra o PedalForge de novo":
        "macOS MIDI did not answer (error {err}); close and open PedalForge again",
    "a USB não aceitou a mensagem (cabo desconectado?)": "USB did not take the message (cable unplugged?)",
    "a pedaleira não respondeu ({what})": "the pedal did not answer ({what})",
    "gravação cancelada": "write cancelled",
    "identificação": "identification",
    " (é uma {other})": " (it is a {other})",
    "a pedaleira conectada não é uma {pedal}: modelo {model}{hint}. Nada foi gravado.":
        "the connected pedal is not a {pedal}: model {model}{hint}. Nothing was written.",
    "procurando a pedaleira...": "looking for the pedal...",
    "{pedal} encontrada (modelo 0x{model:02X}).": "{pedal} found (model 0x{model:02X}).",
    "apagando a flash...": "erasing the flash...",
    "a pedaleira não está no modo de atualização. Nada foi gravado.":
        "the pedal is not in update mode. Nothing was written.",
    "a pedaleira recusou o início (status {status}). Nada foi gravado.":
        "the pedal refused to start (status {status}). Nothing was written.",
    "gravando {n} blocos de 4 KB...": "writing {n} blocks of 4 KB...",
    "bloco {k}": "block {k}",
    "bloco {k}: a pedaleira pediu de novo (status {status})":
        "block {k}: the pedal asked for it again (status {status})",
    "erro de transferência no bloco {k} de {n}": "transfer error at block {k} of {n}",
    "fim": "end",
    "a pedaleira não confirmou o fim da gravação (status {status})":
        "the pedal did not confirm the end of the write (status {status})",
    "gravação concluída.": "write complete.",
    # --- update.summary (send confirmation)
    "Pedaleira: Zoom {pedal}": "Pedal: Zoom {pedal}",
    "Firmware: {p}": "Firmware: {p}",
    "Tamanho: {n} bytes (flash {seg_start:#x}..{end:#x}; livre ate o limite {lim:#x}: {free} B)":
        "Size: {n} bytes (flash {seg_start:#x}..{end:#x}; free up to the {lim:#x} limit: {free} B)",
    "Secoes AIS: {n}": "AIS sections: {n}",
    "E o firmware ORIGINAL {version} da Zoom.": "This is Zoom's ORIGINAL {version} firmware.",
    "Firmware MODIFICADO.": "MODIFIED firmware.",
    "{report} confere: {n} bytes alterados, {p} alteracoes.": "{report} matches: {n} bytes changed, {p} patches.",
    "ATENCAO: {report} ao lado NAO corresponde a este .bin.":
        "WARNING: the {report} next to it does NOT match this .bin.",
    "{report} ilegivel: {error}": "{report} unreadable: {error}",
    # --- update launcher (update.py): file checks and its own dialogs
    "nao comeca com o magico AIS 'TIPA'": "does not start with the AIS magic 'TIPA'",
    "opcode AIS desconhecido {op} em {p}": "unknown AIS opcode {op} at {p}",
    "o stream AIS termina em {p}, mas o arquivo tem {n} bytes": "the AIS stream ends at {p}, but the file has {n} bytes",
    "grande demais para a {pedal}: iria ate {end} na flash (limite {lim}; presets em {presets})":
        "too large for the {pedal}: it would reach {end} in flash (limit {lim}; presets at {presets})",
    "indique o updater oficial da pedaleira (--updater ou PEDALFORGE_UPDATER)":
        "point to the pedal's official updater (--updater or PEDALFORGE_UPDATER)",
    "updater original nao encontrado: {p}": "original updater not found: {p}",
    "nao e um updater oficial conhecido (SHA-256): {p}\nSuportados:\n{names}":
        "not a known official updater (SHA-256): {p}\nSupported:\n{names}",
    "o updater e o da {found}, mas a imagem e para a {pedal}": "the updater is the {found}'s, but the image is for the {pedal}",
    "o recurso BIN do updater nao e o {version} esperado": "the updater's BIN resource is not the expected {version}",
    "no lugar": "in place",
    "acrescentado no fim da .rsrc (RVA {rva})": "appended to the end of .rsrc (RVA {rva})",
    "esta imagem foi feita a partir do firmware da {other}, mas o updater e o da {pedal}":
        "this image was built from the {other}'s firmware, but the updater is the {pedal}'s",
    "Escolha o firmware (.bin)": "Pick the firmware (.bin)",
    "Firmware Zoom (stream AIS)": "Zoom firmware (AIS stream)",
    "Escolha o updater oficial da mesma pedaleira (.exe)": "Pick the official updater of the same pedal (.exe)",
    "Firmware recusado": "Firmware rejected",
    "RECUSADO:": "REJECTED:",
    "\nRecurso no updater: {mode}.": "\nResource in the updater: {mode}.",
    "\nupdater montado em {p}": "\nupdater built at {p}",
    "{pedal} - confirmar firmware": "{pedal} - confirm firmware",
    # --- core messages
    "no maximo {n} IRs": "at most {n} IRs",
    "{filename}: pontos tem de ser um de {taps}": "{filename}: taps must be one of {taps}",
    "{filename}: canal invalido": "{filename}: invalid channel",
    "o nome precisa de 3 linhas": "the name needs 3 lines",
    "linha {n} ('{text}') passa de {lim} caracteres": "line {n} ('{text}') is longer than {lim} characters",
    "'{text}': use so letras, numeros e simbolos simples (sem acentos, aspas ou \\)":
        "'{text}': use only letters, digits and simple symbols (no accents, quotes or \\)",
    "o nome nao pode ficar vazio": "the name can't be empty",
    "{filename}: arquivo sem amostras": "{filename}: file has no samples",
    "este arquivo nao e um updater oficial suportado (SHA-256 diferente). Suportados:\n{entries}":
        "this file is not a supported official updater (SHA-256 differs). Supported:\n{entries}",
    "recurso BIN nao encontrado no updater": "BIN resource not found in the updater",
    "o firmware dentro do updater nao e o {version} esperado":
        "the firmware inside the updater is not the expected {version}",
    "ajuste instavel (raio {radius:.5f}); tente outro IR": "unstable fit (radius {radius:.5f}); try another IR",
    "arquivo de projeto desconhecido": "unknown project file",
    "escolha uma pasta de saida fora da pasta do projeto PedalForge":
        "choose an output folder outside the PedalForge project folder",
    "nada a fazer: adicione IRs ao CabIR ou troque algum CAB": "nothing to do: add IRs to CabIR or swap a CAB",
    "no maximo {n} IRs no CabIR": "at most {n} IRs in CabIR",
    "IR {k}: {filename} -> {taps} pontos, '{name}', cauda cortada {tail_cut:.2f}%":
        "IR {k}: {filename} -> {taps} taps, '{name}', tail cut {tail_cut:.2f}%",
    "nao cabe: faltam {n} B na secao nova": "does not fit: {n} B short in the new section",
    "secao nova: {n} de {size} B ({free} B livres)": "new section: {n} of {size} B ({free} B free)",
    "sem espaço para o processamento liberado ({n} B): use um IR a menos": "no room for the unlocked processing ({n} B): use one IR less",
    "processamento liberado: {mhz} MHz, limite de DSP {limit:g}": "unlocked processing: {mhz} MHz, DSP limit {limit:g}",
    "CAB {n}: ajustando {filename} ...": "CAB {n}: fitting {filename} ...",
    "CAB {n}: {filename}, erro RMS {rms} dB": "CAB {n}: {filename}, RMS error {rms} dB",
    "textos que nao existem no firmware: {texts}": "texts not in the firmware: {texts}",
    "rotulo do CAB {n}: {error}": "CAB {n} label: {error}",
    "{script} recusou a imagem (veja o registro)": "{script} rejected the image (see the log)",
    "o NAM ainda não existe na {pedal}": "NAM does not exist on the {pedal} yet",
    "no maximo {n} IRs no NAM": "at most {n} IRs in NAM",
    "captura: {filename} ({gear})": "capture: {filename} ({gear})",
    "IR {k}: {filename}, erro RMS {rms} dB": "IR {k}: {filename}, RMS error {rms} dB",
}


def verify(files):
    """Problems in the t("...") calls of the given files: missing EN entries, mismatched fields, unused entries."""
    import ast
    import string
    fields = lambda s: sorted(f for _, f, _, _ in string.Formatter().parse(s) if f)
    used_keys, errors = set(), []
    for fname in files:
        tree = ast.parse(open(fname, encoding="utf-8").read())
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and getattr(n.func, "id", None) == "t" and n.args:
                keys, stack = [], [n.args[0]]
                while stack:                                     # literal, or literals inside (nested) a if c else b
                    a = stack.pop()
                    if isinstance(a, ast.Constant) and isinstance(a.value, str):
                        keys.append(a.value)
                    elif isinstance(a, ast.IfExp):
                        stack += [a.body, a.orelse]
                for k in keys:
                    used_keys.add(k)
                    if k not in EN:
                        errors.append(f"{fname}:{n.lineno}: no translation: {k!r}")
                    elif fields(k) != fields(EN[k]):
                        errors.append(f"{fname}:{n.lineno}: fields differ: {k!r}")
                    kw = sorted(x.arg for x in n.keywords)
                    if fields(k) and sorted(set(fields(k))) != kw:
                        errors.append(f"{fname}:{n.lineno}: fields {fields(k)} vs arguments {kw}: {k!r}")
    leftover = [k for k in EN if k not in used_keys]
    return errors, leftover


if __name__ == "__main__":
    from pathlib import Path
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")   # CI's console is cp1252 (no ✓/✗)
    here = Path(__file__).resolve().parent
    errors, leftover = verify([here / f for f in ("core.py", "update.py", "pedals.py", "zoom_usb.py")])
    print("\n".join(errors) or "ok: every text has a translation")
    if leftover:
        print("unused entries:", leftover)
    raise SystemExit(1 if errors else 0)
