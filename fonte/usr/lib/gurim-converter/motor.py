"""Gurim Converter: motor de conversão (sem interface).

analisar(caminho) -> Midia         o que o vídeo é (ffprobe)
sondar() -> Sistema                quais codificadores funcionam de verdade neste PC
planejar(midia, opcoes, sistema)   decide o caminho mais rápido: nada, trocar só o áudio ou converter
Fila(sistema)                      executa os trabalhos, com progresso, cancelamento e troca de caminho se a placa falhar

O que o Resolve abre no Linux vem da lista oficial da Blackmagic (Resolve 20, Rocky Linux, 01/07/2025):
https://documents.blackmagicdesign.com/SupportNotes/DaVinci_Resolve_20_Supported_Codec_List.pdf
"""
import collections
import concurrent.futures
import errno
import glob
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field, replace
from fractions import Fraction

EXTENSOES = {"mp4", "mov", "mkv", "webm", "avi", "m4v", "mts", "m2ts", "ts", "mpg", "mpeg", "wmv", "flv", "mxf",
             "3gp", "ogv", "vob", "asf", "f4v"}


# ---------------------------------------------------------------- análise
@dataclass
class Midia:
    caminho: str
    tamanho: int = 0
    duracao: float = 0.0
    codec: str = ""
    perfil: str = ""
    largura: int = 0      # já com a rotação aplicada
    altura: int = 0
    fps: Fraction = Fraction(0)
    variavel: bool = False
    pix: str = ""
    bits: int = 8
    croma: str = "420"
    alfa: bool = False
    rgb: bool = False
    girado: bool = False
    entrelacado: bool = False
    audios: list = field(default_factory=list)   # [{"codec", "canais", "taxa", "bits"}]
    ext: str = ""

    @property
    def nome(self):
        return os.path.basename(self.caminho)


class ErroDeMidia(Exception):
    """Mensagem pronta para mostrar ao usuário."""


def _arq(caminho):
    # "file:" impede que um nome como "concat:..." ou "-y" seja lido como outra coisa pelo ffmpeg
    return "file:" + os.path.abspath(caminho)


def _fracao(t):
    try:
        return Fraction(t)
    except (ValueError, ZeroDivisionError, TypeError):
        return Fraction(0)


def _pix(pix):
    """(bits, croma, alfa, rgb) a partir do pix_fmt do ffmpeg."""
    m = re.search(r"(?:p|gray|ya)0?(\d+)(?:le|be)$", pix)
    bits = int(m.group(1)) if m else 8
    if re.match(r"(rgba|bgra)64|(rgb|bgr)48", pix):
        bits = 16
    rgb = bool(re.match(r"(gbr|rgb|bgr|argb|abgr|0rgb|0bgr|pal8|x2rgb|x2bgr)", pix))
    alfa = bool(re.match(r"(yuva|ya\d|gbrap|rgba|bgra|argb|abgr)", pix))
    if rgb or "444" in pix or pix.startswith("nv24"):
        croma = "444"
    elif "422" in pix or pix.startswith(("yuyv", "uyvy", "nv16", "p210")):
        croma = "422"
    else:
        croma = "420"
    return bits, croma, alfa, rgb


def analisar(caminho):
    if not os.path.isfile(caminho):
        raise ErroDeMidia("O arquivo não existe mais")
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", _arq(caminho)],
                           capture_output=True, timeout=60, stdin=subprocess.DEVNULL)
        d = json.loads(r.stdout or b"{}")
    except FileNotFoundError:
        raise ErroDeMidia("O FFmpeg não está instalado")
    except (subprocess.TimeoutExpired, ValueError):
        raise ErroDeMidia("Não consegui ler este arquivo")
    faixas = d.get("streams") or []
    v = next((s for s in faixas if s.get("codec_type") == "video"
              and not (s.get("disposition") or {}).get("attached_pic")), None)
    if v is None or not v.get("width"):
        raise ErroDeMidia("Este arquivo não tem vídeo" if faixas else "Não consegui ler este arquivo")
    fmt = d.get("format") or {}
    m = Midia(os.path.abspath(caminho), tamanho=os.path.getsize(caminho))
    m.ext = os.path.splitext(caminho)[1].lower().lstrip(".")
    for origem in (fmt.get("duration"), v.get("duration")):
        try:
            m.duracao = float(origem)
            break
        except (TypeError, ValueError):
            continue
    m.codec, m.perfil, m.pix = v.get("codec_name", "?"), v.get("profile", ""), v.get("pix_fmt", "") or ""
    m.largura, m.altura = int(v["width"]), int(v["height"])
    giro = 0
    for lado in v.get("side_data_list") or []:
        try:
            giro = int(float(lado.get("rotation", giro)))
        except (TypeError, ValueError):
            pass
    m.girado = giro % 360 != 0
    if giro % 180:
        m.largura, m.altura = m.altura, m.largura
    media, base = _fracao(v.get("avg_frame_rate")), _fracao(v.get("r_frame_rate"))
    m.fps = media or base
    m.variavel = bool(media and base and abs(float(media - base)) > 0.01 * float(base))
    m.bits, m.croma, m.alfa, m.rgb = _pix(m.pix)
    m.entrelacado = v.get("field_order") in ("tt", "bb", "tb", "bt")
    for a in faixas:
        if a.get("codec_type") == "audio":
            bits = int(a.get("bits_per_raw_sample") or a.get("bits_per_sample") or 0)
            m.audios.append({"codec": a.get("codec_name", "?"), "canais": int(a.get("channels") or 2),
                             "taxa": int(a.get("sample_rate") or 48000), "bits": bits})
    return m


def miniatura(m, largura=220, altura=124):
    """PNG do vídeo a 10% da duração, ou None."""
    base = ["ffmpeg", "-nostdin", "-v", "error"]
    corte = f"scale={largura}:{altura}:force_original_aspect_ratio=increase,crop={largura}:{altura}"
    for pos in (m.duracao * 0.1, 0):
        try:
            r = subprocess.run(base + ["-ss", f"{pos:.2f}", "-i", _arq(m.caminho), "-map", "0:V:0", "-frames:v", "1",
                                       "-vf", corte, "-c:v", "png", "-f", "image2pipe", "pipe:1"],
                               capture_output=True, timeout=40, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            return None
        if r.stdout:
            return r.stdout
    return None


# ---------------------------------------------------------------- o que funciona neste PC
@dataclass
class Sistema:
    placa: str = ""                # nome para mostrar; "" = nenhuma
    nvidia: bool = False
    le_av1: bool = False           # a placa NVIDIA decodifica AV1 (o Resolve precisa disso no Linux)
    vaapi: str = ""                # /dev/dri/renderD...
    funciona: frozenset = frozenset()    # codificadores testados e aprovados
    ffmpeg: bool = True

    def da_placa(self, formato):
        """Codificador da placa para o formato, ou None."""
        for sufixo in ("nvenc", "qsv", "vaapi"):
            if f"{formato}_{sufixo}" in self.funciona:
                return f"{formato}_{sufixo}"
        return None


DE_CPU = ("libsvtav1", "libaom-av1", "libx265", "libx264", "dnxhd", "prores_aw", "libopus", "flac")


def _ok(cmd, tempo=25):
    try:
        return subprocess.run(cmd, capture_output=True, timeout=tempo, stdin=subprocess.DEVNULL).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def _nome_da_placa():
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"], capture_output=True, text=True,
                           timeout=10)
        if r.returncode == 0 and r.stdout.strip():
            return re.sub(r"^NVIDIA (GeForce )?", "", r.stdout.splitlines()[0].strip()), True
    except (OSError, subprocess.TimeoutExpired):
        pass
    try:
        r = subprocess.run(["lspci", "-mm"], capture_output=True, text=True, timeout=10, env={**os.environ, "LC_ALL": "C"})
        for linha in r.stdout.splitlines():
            p = re.findall(r'"([^"]*)"', linha)
            if len(p) >= 3 and p[0].startswith(("VGA", "3D", "Display")):
                nome = re.search(r"\[(.+)\]", p[2])
                return (nome.group(1) if nome else p[2]), False
    except (OSError, subprocess.TimeoutExpired):
        pass
    return "", False


def sondar():
    """Codifica alguns quadros em cada codificador da placa. Só entra na lista o que funcionou."""
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        return Sistema(ffmpeg=False)
    s = Sistema()
    s.placa, s.nvidia = _nome_da_placa()
    base = ["ffmpeg", "-nostdin", "-v", "error"]
    fonte = ["-f", "lavfi", "-i", "color=gray:s=320x240:r=30:d=0.2"]
    sai = ["-f", "null", "-"]
    try:
        lista = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired):
        return Sistema(ffmpeg=False)
    tem = set(re.findall(r"^ [VA]\S+ +(\S+)", lista, re.M))
    testes = {}
    for f in ("h264", "hevc", "av1"):
        if s.nvidia and f"{f}_nvenc" in tem:
            testes[f"{f}_nvenc"] = base + fonte + ["-c:v", f"{f}_nvenc"] + sai
        if not s.nvidia and f"{f}_qsv" in tem:
            testes[f"{f}_qsv"] = base + fonte + ["-pix_fmt", "nv12", "-c:v", f"{f}_qsv"] + sai
        for no in sorted(glob.glob("/dev/dri/renderD*")):
            if f"{f}_vaapi" in tem:
                testes[f"{f}_vaapi", no] = (base + ["-vaapi_device", no] + fonte
                                            + ["-vf", "format=nv12,hwupload", "-c:v", f"{f}_vaapi"] + sai)

    def le_av1():
        if not (s.nvidia and "libsvtav1" in tem):
            return False
        with tempfile.TemporaryDirectory(prefix="gurim-converter-") as d:
            a = os.path.join(d, "a.mkv")
            return _ok(base + fonte + ["-c:v", "libsvtav1", "-preset", "12", a]) and _ok(
                base + ["-hwaccel", "cuda", "-hwaccel_output_format", "cuda", "-i", a, "-vf",
                        "hwdownload,format=nv12"] + sai)

    with concurrent.futures.ThreadPoolExecutor(4) as ex:
        av1 = ex.submit(le_av1)
        res = {k: ex.submit(_ok, c) for k, c in testes.items()}
    funciona = {c for c in DE_CPU if c in tem}
    for k, f in res.items():
        if not f.result():
            continue
        if isinstance(k, tuple):
            if s.vaapi and s.vaapi != k[1]:
                continue            # uma placa só: a primeira que funcionou
            s.vaapi = k[1]
            k = k[0]
        funciona.add(k)
    s.le_av1, s.funciona = av1.result(), frozenset(funciona)
    return s


# ---------------------------------------------------------------- escolhas do usuário
OBJETIVOS = ("editar", "qualidade", "menor", "audio")
FORMATOS = ("auto", "dnxhr_lb", "dnxhr_sq", "dnxhr_hq", "dnxhr_hqx", "dnxhr_444", "prores_proxy", "prores_lt",
            "prores_422", "prores_hq", "prores_4444", "av1", "hevc", "h264")
RESOLUCOES = (0, 2160, 1440, 1080, 720)
QUADROS = ("0", "24000/1001", "24", "25", "30000/1001", "30", "50", "60000/1001", "60")
CORES = ("auto", "8", "10", "12")
AUDIOS = ("auto", "copiar", "pcm16", "pcm24")
PROCESSAMENTOS = ("auto", "placa", "cpu", "lento")


@dataclass
class Opcoes:
    edicao: str = "gratuito"       # gratuito | studio
    objetivo: str = "editar"
    formato: str = "auto"
    resolucao: int = 0             # lado menor da saída (reduz ou amplia); 0 = original
    quadros: str = "0"
    cor: str = "auto"              # bits por cor
    audio: str = "auto"
    processamento: str = "auto"


NOMES = {"dnxhr_lb": "DNxHR LB", "dnxhr_sq": "DNxHR SQ", "dnxhr_hq": "DNxHR HQ", "dnxhr_hqx": "DNxHR HQX",
         "dnxhr_444": "DNxHR 444", "prores_proxy": "ProRes Proxy", "prores_lt": "ProRes LT", "prores_422": "ProRes 422",
         "prores_hq": "ProRes HQ", "prores_4444": "ProRes 4444", "av1": "AV1", "hevc": "H.265", "h264": "H.264",
         "vp9": "VP9", "prores": "ProRes", "dnxhd": "DNxHR", "mpeg2video": "MPEG-2", "mpeg4": "MPEG-4",
         "mjpeg": "Motion JPEG", "vp8": "VP8", "wmv3": "WMV", "vc1": "VC-1", "theora": "Theora", "ffv1": "FFV1",
         "aac": "AAC", "mp3": "MP3", "opus": "Opus", "flac": "FLAC", "ac3": "AC-3", "eac3": "E-AC-3",
         "vorbis": "Vorbis", "dts": "DTS", "alac": "ALAC"}


def nome_codec(c):
    return "PCM" if c.startswith("pcm_") else NOMES.get(c, c.upper())


# ---------------------------------------------------------------- o que o Resolve abre
CONTEINER = {"prores": ("mov", "mkv"), "dnxhd": ("mov", "mxf"), "av1": ("mov", "mp4", "mkv"),
             "h264": ("mov", "mp4", "mkv"), "hevc": ("mov", "mp4", "mkv"), "vp9": ("mov", "mp4", "mkv"),
             "ffv1": ("mov", "mkv")}
COPIA = {"mov": {"aac", "mp3", "ac3", "eac3", "alac"}, "mp4": {"aac", "mp3", "ac3", "eac3", "alac", "flac", "opus"}}
AUDIO_OK = {"pcm_s16le", "pcm_s24le", "pcm_s32le", "pcm_s16be", "pcm_s24be", "pcm_s32be", "mp3", "flac", "opus", "ac3"}


def video_abre(m, edicao, sis):
    c = m.codec
    if c in ("prores", "dnxhd", "ffv1"):
        return True
    if c == "vp9":
        return True
    if c == "av1":
        return sis.le_av1 and m.croma == "420"
    if c in ("h264", "hevc"):
        # 4:2:2 e 4:4:4 (e H.264 de 10 bits) dependem da placa: convertidos por segurança
        return edicao == "studio" and m.croma == "420" and m.bits <= (8 if c == "h264" else 10)
    return False


def audio_abre(m):
    return all(a["codec"] in AUDIO_OK for a in m.audios)


# ---------------------------------------------------------------- plano
MUDO = "O Resolve não abre este áudio no Linux: o vídeo ficará sem som nele."


@dataclass
class Plano:
    tipo: str                      # nada | copiar | converter | impossivel
    texto: str
    ext: str = "mov"
    formato: str = ""              # formato do vídeo de saída
    tentativas: list = field(default_factory=list)   # [(como, entrada, saída)]
    previsto: int = 0              # bytes; 0 = não dá para prever
    exato: bool = False            # False: valor máximo ou aproximado
    faixa: str = "cpu"             # copia | placa | cpu
    aviso: str = ""


_PRORES = {"prores_proxy": 0, "prores_lt": 1, "prores_422": 2, "prores_hq": 3, "prores_4444": 4}
_PRORES_MBPS = {"prores_proxy": 45, "prores_lt": 102, "prores_422": 147, "prores_hq": 220, "prores_4444": 330}
_DNX = {"dnxhr_lb": 5888, "dnxhr_sq": 18944, "dnxhr_hq": 28672, "dnxhr_hqx": 28672, "dnxhr_444": 57344}


def tamanho_dnxhr(formato, w, h):
    """Bytes por quadro: o DNxHR tem tamanho fixo (mesma conta do ffmpeg)."""
    n = ((h + 15) // 16) * ((w + 15) // 16) * _DNX[formato] // 255
    return max((n + 2048) // 4096 * 4096, 8192)


def _copia_cabe(codec, ext):
    return ext == "mkv" or codec in COPIA.get(ext, ()) or (ext == "mov" and codec.startswith("pcm_"))


def _audio(m, op, ext, menor=False):
    """Argumentos e bytes por segundo do áudio de saída."""
    if not m.audios:
        return [], 0
    args, bps = [], 0
    for i, a in enumerate(m.audios):
        if op.audio == "copiar" and _copia_cabe(a["codec"], ext):
            args += [f"-c:a:{i}", "copy"]
            bps += a["taxa"] * a["canais"] * 2 if a["codec"].startswith("pcm_") else 24000
            continue
        alto = a["bits"] > 16 or op.audio == "pcm24"
        if op.audio == "pcm16":
            alto = False
        bruto = a["taxa"] * a["canais"] * (3 if alto else 2)
        if ext == "mp4":
            if menor and a["canais"] <= 2 and op.audio == "auto":
                args += [f"-c:a:{i}", "libopus", f"-b:a:{i}", "192k"]
                bps += 24000
            elif a["canais"] <= 8:
                args += [f"-c:a:{i}", "flac", f"-sample_fmt:a:{i}", "s32" if alto else "s16"]
                bps += int(bruto * 0.6)
            else:
                args += [f"-c:a:{i}", "pcm_s24le" if alto else "pcm_s16le"]
                bps += bruto
        else:
            args += [f"-c:a:{i}", "pcm_s24le" if alto else "pcm_s16le"]
            bps += bruto
    return args, bps


def _medida(m, limite):
    """Tamanho de saída: o lado menor fica com o valor pedido, mantém a proporção, sempre par."""
    w, h = m.largura, m.altura
    if limite and min(w, h) != limite:
        k = limite / min(w, h)
        w, h = round(w * k), round(h * k)
    return max(2, w // 2 * 2), max(2, h // 2 * 2)


def _formato_auto(m, op, sis):
    if op.objetivo == "qualidade":
        return "prores_4444" if m.alfa or m.croma == "444" else "prores_hq"
    if op.objetivo == "menor":
        if sis.da_placa("av1"):
            return "av1"
        if op.edicao == "studio":
            return "hevc"
        return "av1"
    if m.alfa:
        return "prores_4444"
    if m.croma == "444":
        return "dnxhr_444"
    return "dnxhr_hqx" if (m.bits if op.cor == "auto" else int(op.cor)) > 8 else "dnxhr_hq"


def _bits(m, f, op):
    """(bits por cor da saída, aviso). DNxHR e ProRes têm valor fixo; os outros têm teto."""
    fixo = 10 if f in _PRORES or f in ("dnxhr_hqx", "dnxhr_444") else 8 if f in _DNX else 0
    natural = fixo or (10 if m.bits > 8 and f != "h264" else 8)
    if op.cor == "auto":
        return natural, ""
    bits = fixo or min(int(op.cor), 10 if f == "h264" else 12)
    return bits, "" if bits == int(op.cor) else f"{NOMES[f]} é gravado em {bits} bits, não em {op.cor}."


def _tentativas(m, f, op, sis, w, h, fps):
    """Caminhos possíveis, do mais rápido ao mais garantido: [(como, entrada, saída de vídeo)]."""
    filtros = []
    if m.entrelacado:
        filtros.append("bwdif=mode=send_frame")
    if (w, h) != (m.largura, m.altura):
        filtros.append(f"scale={w}:{h}:flags={'lanczos' if w * h > m.largura * m.altura else 'bicubic'}")
    if m.rgb:                      # sem isto o ffmpeg usa a cor de vídeo antigo (BT.601)
        filtros.append("scale=out_color_matrix=bt709:out_range=tv")
    cor = ["-colorspace", "bt709", "-color_range", "tv"] if m.rgb else []
    taxa = ["-fps_mode", "cfr", "-r", str(fps)] if fps else []

    def sw(pix, *resto, extra=()):
        fs = filtros + list(extra)
        return (["-vf", ",".join(fs)] if fs else []) + taxa + (["-pix_fmt", pix] if pix else []) + cor + list(resto)

    if f in _DNX:
        pix = {"dnxhr_hqx": "yuv422p10le", "dnxhr_444": "yuv444p10le"}.get(f, "yuv422p")
        return [("processador", [], sw(pix, "-c:v", "dnxhd", "-profile:v", f))]
    if f in _PRORES:
        pix = ("yuva444p10le" if m.alfa else "yuv444p10le") if f == "prores_4444" else "yuv422p10le"
        return [("processador", [], sw(pix, "-c:v", "prores_aw", "-profile:v", str(_PRORES[f]), "-vendor", "apl0"))]

    bits = _bits(m, f, op)[0]
    dez = bits > 8
    r = []
    lento = op.processamento == "lento"
    # a placa não grava 12 bits nem H.264 de 10 bits
    placa = sis.da_placa(f) if op.processamento in ("auto", "placa") and bits <= (8 if f == "h264" else 10) else None
    if placa and placa.endswith("nvenc"):
        q = {"h264": "21", "hevc": "25", "av1": "30"}[f]
        cod = ["-c:v", placa, "-preset", "p5", "-rc", "vbr", "-cq", q, "-b:v", "0"]
        direto = (m.codec in ("h264", "hevc", "av1", "vp9", "mpeg2video") and m.croma == "420" and not m.girado
                  and not m.entrelacado and bits == m.bits)
        if direto:
            f_gpu = [f"scale_cuda={w}:{h}"] if (w, h) != (m.largura, m.altura) else []
            r.append(("placa", ["-hwaccel", "cuda", "-hwaccel_output_format", "cuda"],
                      (["-vf", ",".join(f_gpu)] if f_gpu else []) + taxa + cod))
        r.append(("placa", [], sw("p010le" if dez else "yuv420p", *cod)))
    elif placa and placa.endswith("qsv"):
        r.append(("placa", [], sw("p010le" if dez else "nv12", "-c:v", placa, "-global_quality", "25")))
    elif placa:
        r.append(("placa", ["-vaapi_device", sis.vaapi],
                  sw(None, "-c:v", placa, "-rc_mode", "CQP", "-qp", "25",
                     extra=("format=" + ("p010" if dez else "nv12"), "hwupload"))))
    pix = "yuv420p" + (f"{bits}le" if dez else "")
    cpu = {"av1": ("libsvtav1", "-preset", "8", "-crf", "30"),
           "hevc": ("libx265", "-preset", "fast", "-crf", "24", "-x265-params", "log-level=error"),
           "h264": ("libx264", "-preset", "fast", "-crf", "20")}[f]
    if f == "av1" and (lento or bits > 10):       # só o AOM grava 12 bits
        cpu = ("libaom-av1", "-crf", "30", "-b:v", "0", "-cpu-used", "4", "-row-mt", "1")
    elif lento:
        cpu = {"hevc": ("libx265", "-preset", "slow", "-crf", "22", "-x265-params", "log-level=error"),
               "h264": ("libx264", "-preset", "slow", "-crf", "18")}[f]
    if cpu[0] in sis.funciona and not (op.processamento == "placa" and r):
        r.append(("processador", [], sw(pix, "-c:v", *cpu)))
    return r


def _mais_perto(fps):
    """Vídeo de quadros variáveis vira a taxa padrão mais próxima: editor nenhum gosta de 59,83."""
    return min((Fraction(q) for q in QUADROS[1:]), key=lambda q: abs(float(q - fps)))


def planejar(m, op, sis):
    if not m.duracao:
        aviso_dur = "A duração não aparece no arquivo: o progresso não será exato."
    else:
        aviso_dur = ""
    nq = _fracao(op.quadros)
    muda_quadros = bool(nq) and abs(float(nq) - float(m.fps)) > 0.005
    medida = _medida(m, op.resolucao)
    redimensiona = bool(op.resolucao) and min(m.largura, m.altura) != op.resolucao
    muda_cor = op.cor != "auto" and int(op.cor) != m.bits
    abre = video_abre(m, op.edicao, sis)

    so_audio = op.objetivo == "audio" and op.formato == "auto"
    if so_audio and op.audio == "copiar":
        op = replace(op, audio="auto")    # pediu para corrigir o áudio: copiar não corrigiria
    audio_ok = audio_abre(m) or op.audio == "copiar"
    pronto_para_editar = abre and op.objetivo in ("editar", "qualidade") and op.formato == "auto" and not redimensiona \
        and not muda_quadros and not muda_cor
    if op.objetivo == "qualidade" and op.formato == "auto" and m.codec not in ("prores", "dnxhd", "ffv1"):
        pronto_para_editar = False       # quem pede ProRes recebe ProRes

    if so_audio or pronto_para_editar:
        if so_audio and not m.audios:
            return Plano("impossivel", "Este vídeo não tem áudio")
        aviso = "" if abre else "O áudio será corrigido, mas o Resolve escolhido não abre este vídeo."
        if m.variavel and abre:
            aviso = "Quadros por segundo variáveis: se o som sair do lugar, escolha os quadros em Saída."
        if so_audio and (redimensiona or muda_quadros or muda_cor):
            aviso = aviso or "Só o áudio muda: resolução, quadros e cor ficam como no original."
        if op.audio == "copiar" and not audio_abre(m):
            aviso = MUDO
        if audio_ok and op.audio in ("auto", "copiar") and m.ext in CONTEINER.get(m.codec, ()):
            if not abre:
                return Plano("impossivel", "O áudio já serve; o vídeo precisa ser convertido")
            return Plano("nada", "Pronto para o Resolve: nada a fazer", aviso=aviso)
        ext = ("mp4" if m.codec in ("av1", "vp9") else
               "mov" if m.codec in ("prores", "dnxhd", "h264", "hevc", "mjpeg", "mpeg4", "mpeg2video") else "mkv")
        if op.audio == "copiar" and "mkv" in CONTEINER.get(m.codec, ()) and not all(_copia_cabe(a["codec"], ext) for a in m.audios):
            ext = "mkv"
        aud, bps = _audio(m, op, ext)
        saida = ["-c:v", "copy"] + (["-tag:v", "hvc1"] if m.codec == "hevc" and ext != "mkv" else [])
        p = Plano("copiar", "Só trocar o áudio: o vídeo já serve" if not audio_ok else
                  "Só trocar a embalagem: o vídeo já serve", ext, m.codec, [("cópia", [], saida + aud)],
                  int(m.tamanho + bps * m.duracao), faixa="copia", aviso=aviso or aviso_dur)
        if not abre:
            p.texto = "Só trocar o áudio: o vídeo fica intacto"
        elif op.objetivo != "audio":      # se a cópia falhar, converte
            reserva = _converter(m, op, sis, medida, nq, "")
            p.tentativas += [t for t in reserva.tentativas] if reserva.ext == ext else []
        return p
    return _converter(m, op, sis, medida, nq, aviso_dur)


def _converter(m, op, sis, medida, nq, aviso):
    f = op.formato if op.formato != "auto" else _formato_auto(m, op, sis)
    w, h = medida
    if f in _DNX and (w < 256 or h < 120):
        f = "prores_hq"            # o DNxHR não aceita imagem menor que 256x120
    fps = nq or (_mais_perto(m.fps) if m.variavel else m.fps)
    ext = "mov" if f in _DNX or f in _PRORES else "mp4"
    _, aviso_cor = _bits(m, f, op)
    aviso = aviso_cor or aviso
    if op.audio == "copiar" and not all(_copia_cabe(a["codec"], ext) for a in m.audios):
        if ext == "mp4":
            ext = "mkv"
        else:
            aviso = "O arquivo .mov não aceita este áudio: ele será convertido para PCM."
    ts = _tentativas(m, f, op, sis, w, h, fps)
    if not ts:
        return Plano("impossivel", f"Este PC não tem como gravar em {NOMES[f]}")
    aud, bps = _audio(m, op, ext, menor=op.objetivo == "menor")
    if f == "hevc" and ext != "mkv":
        aud = ["-tag:v", "hvc1"] + aud
    bits = _bits(m, f, op)[0]
    p = Plano("converter", f"Converter para {NOMES[f]}" + (f", {bits} bits" if bits > 8 and f not in _PRORES else ""), ext, f,
              [(c, e, s + aud) for c, e, s in ts], faixa="placa" if ts[0][0] == "placa" else "cpu", aviso=aviso)
    if (w, h) != (m.largura, m.altura) and op.resolucao:
        p.texto += f" em {'4K' if min(w, h) == 2160 else f'{min(w, h)}p'}" + (" (ampliado)" if w * h > m.largura * m.altura else "")
    if nq:
        p.texto += f", {float(nq):.2f}".rstrip("0").rstrip(".").replace(".", ",") + " fps"
    quadros = float(fps) * m.duracao
    if f in _DNX:
        p.previsto, p.exato = int(tamanho_dnxhr(f, w, h) * quadros + bps * m.duracao), True
    elif f in _PRORES:
        p.previsto = int(_PRORES_MBPS[f] * 1e6 / 8 / 29.97 / 2073600 * w * h * quadros + bps * m.duracao)
    if f in ("hevc", "h264") and op.edicao == "gratuito" and not p.aviso:
        p.aviso = "O Resolve gratuito não abre este formato no Linux."
    if f == "av1" and not sis.le_av1 and not p.aviso:
        p.aviso = "O Resolve só abre AV1 no Linux com placa NVIDIA que leia AV1."
    if f == "av1" and bits > 10 and not p.aviso:
        p.aviso = "AV1 de 12 bits é para guardar: a placa não lê, e o Resolve pode não abrir."
    if op.audio == "copiar" and not p.aviso and any(a["codec"] not in AUDIO_OK and _copia_cabe(a["codec"], ext) for a in m.audios):
        p.aviso = MUDO
    return p


# ---------------------------------------------------------------- execução
@dataclass(eq=False)
class Trabalho:
    midia: Midia
    plano: Plano
    pasta: str
    estado: str = "fila"           # fila | convertendo | feito | falhou | parado
    fracao: float = 0.0
    inicio: float = 0.0
    fim: float = 0.0
    como: str = ""
    destino: str = ""
    erro: str = ""
    nota: str = ""
    registro: str = ""             # últimas linhas do ffmpeg, para suporte
    _proc: object = None
    _parar: bool = False

    @property
    def peso(self):
        if self.plano.tipo == "copiar":
            return max(self.midia.tamanho / 4e8, 0.1)
        return max(self.midia.duracao, 0.1) * self.midia.largura * self.midia.altura / 2e6

    def restante(self):
        """Segundos que faltam, ou None enquanto não dá para saber."""
        passou = time.monotonic() - self.inicio
        if self.estado != "convertendo" or self.fracao < 0.01 or passou < 1.5:
            return None
        return passou * (1 - self.fracao) / self.fracao


def _livre(pasta):
    return shutil.disk_usage(pasta).free


def _motivo(texto):
    t = texto.lower()
    if "no space left" in t:
        return "O disco encheu durante a conversão"
    if "permission denied" in t or "read-only file system" in t:
        return "Sem permissão para gravar nesta pasta"
    if "file too large" in t:
        return "O disco de destino não aceita arquivos deste tamanho"
    if "invalid data found" in t or "moov atom not found" in t:
        return "O vídeo original está danificado ou incompleto"
    if "input/output error" in t:
        return "Erro de leitura ou gravação no disco"
    return "O FFmpeg não conseguiu converter este vídeo"


def _publicar(parcial, pasta, base, ext):
    """Dá o nome final sem nunca passar por cima de outro arquivo."""
    n = 1
    while True:
        alvo = os.path.join(pasta, f"{base}{f' ({n})' if n > 1 else ''}.{ext}")
        try:
            os.close(os.open(alvo, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666))   # reserva o nome
        except FileExistsError:
            n += 1
            continue
        except OSError as e:
            # disco no formato do Windows recusa : | ? * e aspas; nome longo demais também cai aqui
            simples = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", base).encode()[:180].decode(errors="ignore").rstrip(". ") or "video"
            if e.errno not in (errno.EINVAL, errno.ENAMETOOLONG, errno.ENOENT, errno.EPROTO) or simples == base:
                raise
            base = simples
            continue
        try:
            os.replace(parcial, alvo)
        except OSError:
            os.unlink(alvo)        # é a reserva vazia que acabamos de criar
            raise
        return alvo


def comando(t, tentativa, parcial):
    _, entrada, saida = tentativa
    cmd = []
    if shutil.which("setpriv"):    # se o app cair, o ffmpeg para junto
        cmd += ["setpriv", "--pdeathsig", "TERM"]
    if shutil.which("nice"):       # o resto do PC continua respondendo
        cmd += ["nice", "-n", "5"]
    return cmd + ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-nostats", "-progress", "pipe:1", "-y",
                  *entrada, "-i", _arq(t.midia.caminho), "-map", "0:V:0", "-map", "0:a?", "-dn", "-sn",
                  "-map_metadata", "0", "-map_chapters", "-1", *saida,
                  *(["-movflags", "+faststart"] if t.plano.ext == "mp4" else []), _arq(parcial)]


class Fila:
    """Três faixas ao mesmo tempo: cópias (disco), placa (2 por vez) e processador (1 por vez, usa todos os núcleos)."""
    VAGAS = {"copia": 1, "placa": 2, "cpu": 1}

    def __init__(self, ao_terminar=None):
        self.trabalhos = []
        self.ao_terminar = ao_terminar      # chamada fora da thread da interface
        self._trava = threading.Lock()
        self._vivos = 0

    @property
    def rodando(self):
        return self._vivos > 0

    def iniciar(self, trabalhos):
        with self._trava:
            if self._vivos:
                raise RuntimeError("a fila já está rodando")
            self.trabalhos = list(trabalhos)
            faixas = {k: collections.deque() for k in self.VAGAS}
            for t in self.trabalhos:
                faixas[t.plano.faixa].append(t)
            linhas = [threading.Thread(target=self._faixa, args=(d,), daemon=True)
                      for k, d in faixas.items() for _ in range(min(self.VAGAS[k], len(d)))]
            self._vivos = len(linhas)
        for x in linhas:
            x.start()

    def _faixa(self, d):
        try:
            while True:
                try:
                    t = d.popleft()
                except IndexError:
                    break
                self._executar(t)
        finally:
            with self._trava:
                self._vivos -= 1
                ultimo = self._vivos == 0
            if ultimo and self.ao_terminar:
                self.ao_terminar()

    def parar(self, trabalho=None):
        for t in ([trabalho] if trabalho else self.trabalhos):
            with self._trava:
                if t.estado not in ("fila", "convertendo"):
                    continue
                t._parar = True
                if t.estado == "fila":
                    t.estado = "parado"
                p = t._proc
            if p and p.poll() is None:
                p.terminate()
                k = threading.Timer(8, lambda p=p: p.poll() is None and p.kill())   # se travar ao fechar
                k.daemon = True
                k.start()

    def fracao(self):
        total = sum(t.peso for t in self.trabalhos)
        feito = sum(t.peso * (t.fracao if t.estado in ("fila", "convertendo") else 1) for t in self.trabalhos)
        return feito / total if total else 1.0

    # ------------------------------------------------ um trabalho
    def _executar(self, t):
        with self._trava:
            if t._parar:
                t.estado = "parado"
                return
            t.estado, t.inicio = "convertendo", time.monotonic()
        parcial = None
        try:
            os.makedirs(t.pasta, exist_ok=True)
            if t.plano.previsto and t.plano.tipo == "copiar" or t.plano.exato:
                if _livre(t.pasta) < t.plano.previsto * 1.02:
                    raise ErroDeMidia("Falta espaço no disco de destino")
            parcial = os.path.join(t.pasta, f".gurim-{uuid.uuid4().hex[:12]}.parcial.{t.plano.ext}")
            for i, tentativa in enumerate(t.plano.tentativas):
                t.como, t.fracao, t.inicio = tentativa[0], 0.0, time.monotonic()
                rc = self._ffmpeg(t, comando(t, tentativa, parcial))
                if t._parar:
                    t.estado = "parado"
                    return
                if rc == 0 and self._conferir(t, parcial):
                    if i and t.plano.tentativas[0][0] != tentativa[0]:
                        t.nota = f"O primeiro caminho ({t.plano.tentativas[0][0]}) falhou; usei o {tentativa[0]}"
                    break
                if "no space left" in t.registro.lower():
                    raise ErroDeMidia(_motivo(t.registro))
            else:
                raise ErroDeMidia(t.erro or _motivo(t.registro))
            t.erro = ""
            base = os.path.splitext(t.midia.nome)[0]
            t.destino = _publicar(parcial, t.pasta, base, t.plano.ext)
            if t.plano.formato in ("av1", "hevc", "h264") and t.plano.tipo == "converter" and not t.nota \
                    and os.path.getsize(t.destino) >= t.midia.tamanho:
                t.nota = "Ficou maior que o original: este vídeo já era bem comprimido"
            t.fracao, t.estado = 1.0, "feito"
        except ErroDeMidia as e:
            t.erro, t.estado = str(e), "falhou"
        except OSError as e:
            t.erro, t.estado = _motivo(e.strerror or ""), "falhou"
            t.registro += f"\n{e}"
        finally:
            t.fim, t._proc = time.monotonic(), None
            if parcial and os.path.exists(parcial):
                try:
                    os.unlink(parcial)
                except OSError:
                    pass

    def _ffmpeg(self, t, cmd):
        linhas = collections.deque(maxlen=40)
        with self._trava:
            if t._parar:
                return -1
            t._proc = p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                           stderr=subprocess.PIPE, text=True, errors="replace")

        def erros():
            for x in p.stderr:
                linhas.append(x.rstrip()[:400])
        le = threading.Thread(target=erros, daemon=True)
        le.start()
        for x in p.stdout:
            if x.startswith("out_time_us=") and t.midia.duracao:
                try:
                    t.fracao = max(t.fracao, min(int(x[12:]) / 1e6 / t.midia.duracao, 0.999))
                except ValueError:
                    pass
        rc = p.wait()
        le.join(2)
        p.stdout.close()
        if not le.is_alive():
            p.stderr.close()
        t.registro = "\n".join(linhas)
        return rc

    @staticmethod
    def _conferir(t, parcial):
        """O arquivo gravado abre, tem vídeo e todas as faixas de áudio?"""
        try:
            r = analisar(parcial)
        except ErroDeMidia:
            t.erro = "O arquivo gravado não passou na conferência"
            return False
        if len(r.audios) != len(t.midia.audios):
            t.erro = "O arquivo gravado saiu sem uma faixa de áudio"
            return False
        d = t.midia.duracao
        if d and r.duracao < d - max(1.0, d * 0.02):
            t.nota = "O resultado ficou mais curto: o original pode estar danificado no fim"
        return True
