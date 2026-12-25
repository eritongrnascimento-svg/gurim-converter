"""Gurim Converter: a janela. O trabalho pesado fica todo em motor.py, fora da thread da interface."""
import concurrent.futures
import json
import math
import os
import time

import cairo
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango  # noqa: E402

import gurim_aparencia as AP  # noqa: E402
import gurim_motor as M  # noqa: E402
import motor as N  # noqa: E402

NOME, VERSAO, APP_ID = "Gurim Converter", "1.0.1", "io.github.gurim.Converter"
V, H = Gtk.Orientation.VERTICAL, Gtk.Orientation.HORIZONTAL
CONFIG = os.path.join(GLib.get_user_config_dir(), "gurim", "converter.json")

CSS = """
.gc { background-color: @m_opaco; color: @m_texto; }
.gc label { color: @m_texto; }
.gc headerbar { background-image: none; background-color: @m_opaco; border: none; border-bottom: 1px solid @m_linha;
  box-shadow: none; min-height: 44px; padding: 0 8px; }
.gc scrolledwindow, .gc viewport { background: transparent; border: none; }
.gc label.titulo { font-weight: 800; font-size: 11.5pt; }
.gc label.grande { font-weight: 800; font-size: 15pt; }
.gc label.nome { font-weight: 700; }
.gc label.sub { color: @m_suave; font-size: 9pt; }
.gc label.fraco, .gc image.fraco { color: @m_fraco; }
.gc label.rotulo { font-family: "JetBrains Mono", monospace; font-size: 7.5pt; letter-spacing: 2px; color: @m_fraco; }
.gc label.secao { margin-top: 12px; }
.gc label.mono { font-family: "JetBrains Mono", monospace; font-size: 8.5pt; color: @m_suave; }
.gc label.pct { font-family: "JetBrains Mono", monospace; font-size: 12pt; font-weight: 700; }
.gc label.ok, .gc image.ok { color: @m_ok; }
.gc label.aviso, .gc image.aviso { color: @m_aviso; }
.gc label.erro, .gc image.erro { color: @m_perigo; }
.gc label.acao, .gc image.acao { color: @m_destaque; }
.gc-card { background-color: @m_card; border: 1px solid @m_linha; border-radius: 4px; padding: 10px 12px; }
.gc-card.ativo { background-color: @m_card2; border-color: @m_linha2; box-shadow: inset 2px 0 @m_destaque; }
.gc-soltar { border: 1px dashed @m_linha2; border-radius: 4px; padding: 12px; }
.gc-soltar.sobre { border-color: @m_destaque; background-color: alpha(@m_destaque, .08); }
.gc-painel { background-color: alpha(@m_texto, 0.03); border-left: 1px solid @m_linha; padding: 14px; }
.gc button:not(.titlebutton) { background-image: none; background-color: transparent; border: 1px solid @m_linha2; border-radius: 4px;
  box-shadow: none; text-shadow: none; padding: 5px 11px; color: @m_texto; }
.gc button:not(.titlebutton):hover { background-color: @m_card2; }
.gc button:disabled { opacity: .45; }
.gc button:focus { outline: 2px solid alpha(@m_destaque, 0.8); outline-offset: 1px; }
.gc button.plano { border-color: transparent; padding: 4px 6px; }
.gc button.link { border-color: transparent; padding: 0 4px; min-height: 0; }
.gc button.link label { color: @m_destaque; font-size: 9pt; }
.gc button.principal { background-color: @m_destaque; border-color: @m_destaque; padding: 10px; }
.gc button.principal:hover { background-color: shade(@m_destaque, 1.08); }
.gc button.principal label, .gc button.principal image { color: @m_sobre_destaque; font-weight: 800; }
.gc button.parar label, .gc button.parar image { color: @m_perigo; font-weight: 700; }
.gc button.parar { padding: 10px; border-color: alpha(@m_perigo, .5); }
.gc .seg button { border-radius: 0; }
.gc .seg button:first-child { border-radius: 4px 0 0 4px; }
.gc .seg button:last-child { border-radius: 0 4px 4px 0; }
.gc .seg button:checked { background-color: alpha(@m_destaque, .12); border-color: @m_destaque; }
.gc .seg button:checked label { color: @m_destaque; font-weight: 700; }
.gc button.objetivo { background-color: @m_card; border-color: @m_linha; padding: 7px 8px; }
.gc button.objetivo:hover { background-color: @m_card2; }
.gc button.objetivo:checked { background-color: @m_card2; border-color: @m_linha2; box-shadow: inset 2px 0 @m_destaque; }
.gc button.objetivo image { color: @m_fraco; }
.gc button.objetivo:checked image { color: @m_destaque; }
.gc button.pronto { background-color: @m_card; border-color: @m_linha; padding: 5px 4px; }
.gc button.pronto:hover { background-color: @m_card2; }
.gc button.pronto:checked { background-color: alpha(@m_destaque, .12); border-color: @m_destaque; }
.gc button.pronto:checked label { color: @m_destaque; font-weight: 700; }
.gc combobox button { background-color: @m_campo; padding: 3px 8px; }
.gc combobox cellview { color: @m_texto; }
.gc progressbar trough { background-image: none; background-color: alpha(@m_texto, .10); border: none; min-height: 5px; border-radius: 3px; }
.gc progressbar progress { background-image: none; background-color: @m_marca; border: none; min-height: 5px; border-radius: 3px; }
.gc progressbar.feito progress { background-color: @m_ok; }
"""


# ---------------------------------------------------------------- peças
def cl(w, *cs):
    for c in cs:
        w.get_style_context().add_class(c)
    return w


def so(w, todas, *cs):
    """Deixa só as classes pedidas entre as de `todas`."""
    ctx = w.get_style_context()
    for c in todas:
        (ctx.add_class if c in cs else ctx.remove_class)(c)


def L(t="", *cs, quebra=False, fim=None):
    w = cl(Gtk.Label(label=t, xalign=0), *cs)
    if quebra:
        w.set_line_wrap(True)
        w.set_max_width_chars(34)
    if fim:
        w.set_ellipsize(fim)
    return w


def I(n, tam=16, *cs):
    i = cl(Gtk.Image.new_from_icon_name(n, Gtk.IconSize.MENU), *cs)
    i.set_pixel_size(tam)
    return i


def cx(o, esp, *ws, cs=()):
    b = cl(Gtk.Box(orientation=o, spacing=esp), *cs)
    for w in ws:
        exp = isinstance(w, tuple)
        b.pack_start(w[0] if exp else w, exp, exp, 0)
    return b


def B(t=None, icone=None, *cs, ao=None, dica=None, tipo=Gtk.Button):
    b = cl(tipo(), *cs)
    dentro = cx(H, 7, *([I(icone)] if icone else []), *([L(t)] if t else []))
    dentro.set_halign(Gtk.Align.CENTER)
    b.add(dentro)
    b.rotulo = dentro.get_children()[-1] if t else None
    if dica:
        b.set_tooltip_text(dica)
        b.get_accessible().set_name(dica)
    if ao:
        b.connect("clicked", lambda *_: ao())
    return b


def marca(tam):
    def d(w, c):
        s = tam / 32
        c.scale(s, s)
        _, cor = w.get_style_context().lookup_color("m_destaque")
        Gdk.cairo_set_source_rgba(c, cor)
        c.set_line_width(2.4)
        c.set_line_join(cairo.LINE_JOIN_ROUND)
        c.set_line_cap(cairo.LINE_CAP_ROUND)
        c.rectangle(3, 7, 26, 18)
        c.stroke()
        c.move_to(9, 16)
        c.line_to(21, 16)
        c.move_to(17, 12)
        c.line_to(21.5, 16)
        c.line_to(17, 20)
        c.stroke()
    a = Gtk.DrawingArea(valign=Gtk.Align.CENTER)
    a.set_size_request(tam, tam)
    a.connect("draw", d)
    return a


def relogio(s):
    s = int(round(s))
    return f"{s // 3600}:{s % 3600 // 60:02}:{s % 60:02}" if s >= 3600 else f"{s // 60}:{s % 60:02}"


def falta(s):
    if s < 60:
        return "menos de 1 min"
    return f"cerca de {math.ceil(s / 60)} min" if s < 3600 else f"cerca de {s / 3600:.1f} h".replace(".", ",")


def tamanho(b):
    for u, d in (("TB", 1e12), ("GB", 1e9), ("MB", 1e6)):
        if b >= d:
            return f"{b / d:.{0 if b / d >= 100 or u == 'MB' else 1}f} {u}".replace(".", ",")
    return f"{max(1, round(b / 1e3))} KB"


def quadros(f):
    f = float(f)
    return f"{f:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def descrever(m):
    p = [f"{m.largura}×{m.altura}" if m.altura > m.largura or m.altura not in (480, 720, 1080, 1440, 2160)
         else f"{m.altura}p"]
    if m.fps:
        p.append(quadros(m.fps) + (" fps em média" if m.variavel else " fps"))
    p.append(N.nome_codec(m.codec) + (f" {m.bits} bits" if m.bits > 8 else ""))
    sons = list(dict.fromkeys(N.nome_codec(a["codec"]) for a in m.audios))
    p.append("sem áudio" if not sons else " e ".join(sons) + (f", {len(m.audios)} faixas" if len(m.audios) > 1 else ""))
    return " · ".join(p + [tamanho(m.tamanho)])


# ---------------------------------------------------------------- um vídeo da lista
class Cartao(Gtk.Box):
    CORES = ("ok", "acao", "aviso", "erro", "fraco")

    def __init__(self, janela, caminho):
        super().__init__(orientation=H, spacing=13)
        cl(self, "gc-card")
        self.janela, self.caminho = janela, caminho
        self.midia = self.plano = self.trabalho = None
        self.erro, self._pix, self._visto = "", None, None
        self.quadro = Gtk.DrawingArea(valign=Gtk.Align.CENTER)
        self.quadro.set_size_request(110, 62)
        self.quadro.connect("draw", self._desenhar)
        self.l_nome = L(os.path.basename(caminho).replace("\n", " "), "nome", fim=Pango.EllipsizeMode.MIDDLE)
        self.l_nome.set_tooltip_text(caminho)
        self.l_estado = L("", "fraco")
        self.l_origem = L("Lendo o vídeo…", "sub", fim=Pango.EllipsizeMode.END)
        self.barra = Gtk.ProgressBar(no_show_all=True)
        self.icone = I("content-loading-symbolic", 14, "fraco")
        self.l_acao = L("", "sub", fim=Pango.EllipsizeMode.END)
        self.l_fim = L("", "mono")
        self.b_link = B("Abrir pasta", None, "link", ao=self._link)
        self.b_link.set_no_show_all(True)
        self.b_link.get_child().show_all()
        self.l_nota = L("", "sub", "aviso", fim=Pango.EllipsizeMode.END)
        self.l_nota.set_no_show_all(True)
        corpo = cx(V, 5, cx(H, 8, (self.l_nome,), self.l_estado), self.l_origem, self.barra,
                   cx(H, 6, self.icone, (self.l_acao,), self.l_fim, self.b_link), self.l_nota)
        corpo.set_valign(Gtk.Align.CENTER)
        self.b_tirar = B(None, "window-close-symbolic", "plano", ao=lambda: janela.tirar(self), dica="Tirar da lista")
        self.b_tirar.set_valign(Gtk.Align.CENTER)
        self.pack_start(self.quadro, False, False, 0)
        self.pack_start(corpo, True, True, 0)
        self.pack_start(self.b_tirar, False, False, 0)
        self.show_all()

    def _desenhar(self, w, c):
        lg, al = w.get_allocated_width(), w.get_allocated_height()
        c.rectangle(0, 0, lg, al)
        c.set_source_rgba(.5, .55, .7, .18)
        c.fill()
        if self._pix:
            c.save()
            c.scale(110 / self._pix.get_width(), 62 / self._pix.get_height())
            Gdk.cairo_set_source_pixbuf(c, self._pix, 0, 0)
            c.paint()
            c.restore()
        if self.midia and self.midia.duracao:
            t = relogio(self.midia.duracao)
            c.select_font_face("JetBrains Mono")
            c.set_font_size(9)
            larg = c.text_extents(t).x_advance
            c.rectangle(lg - larg - 11, al - 16, larg + 8, 13)
            c.set_source_rgba(0, 0, 0, .65)
            c.fill()
            c.move_to(lg - larg - 7, al - 6)
            c.set_source_rgb(1, 1, 1)
            c.show_text(t)

    def por_miniatura(self, png):
        try:
            carga = GdkPixbuf.PixbufLoader.new_with_type("png")
            carga.write(png)
            carga.close()
            self._pix = carga.get_pixbuf()
        except GLib.Error:
            return
        self.quadro.queue_draw()

    def _link(self):
        t = self.trabalho
        if t and t.estado == "feito":
            self.janela.mostrar_na_pasta(t.destino)
        elif t and t.estado == "falhou":
            self.janela.detalhes(t)

    @property
    def aberto(self):
        """Ainda pode ser convertido?"""
        return bool(self.plano and self.plano.tipo in ("copiar", "converter")
                    and (self.trabalho is None or self.trabalho.estado in ("falhou", "parado")))

    @property
    def ocupado(self):
        return bool(self.trabalho and self.trabalho.estado in ("fila", "convertendo"))

    def atualizar(self):
        t, p = self.trabalho, self.plano
        foto = (id(t), id(p), t and (t.estado, int(t.fracao * 1000), int(t.restante() or -1)), self.erro,
                self.janela.fila.rodando)
        if foto == self._visto:
            return
        self._visto = foto
        estado = t.estado if t else ""
        so(self, ("ativo",), *(["ativo"] if estado == "convertendo" else []))
        self.l_origem.set_text(descrever(self.midia) if self.midia else (self.erro and " " or "Lendo o vídeo…"))
        nota, cor_nota, link = "", "aviso", ""
        self.barra.set_visible(estado in ("convertendo", "feito"))
        self.l_estado.set_text("")
        self.l_fim.set_text("")
        so(self.l_estado, ("fraco", "ok", "erro", "pct", "sub"), "fraco", "sub")
        ic, cor, txt = "content-loading-symbolic", "fraco", ""
        if self.erro:
            ic, cor, txt = "dialog-warning-symbolic", "erro", self.erro
        elif estado == "convertendo":
            self.barra.set_fraction(t.fracao)
            so(self.barra, ("feito",))
            so(self.l_estado, ("fraco", "ok", "erro", "pct", "sub"), "pct")
            self.l_estado.set_text(f"{int(t.fracao * 100)}%")
            ic, cor = "media-playback-start-symbolic", "acao"
            txt = ("Trocando o áudio, vídeo intacto" if t.como == "cópia"
                   else f"{N.nome_codec(p.formato)} · {'na placa de vídeo' if t.como == 'placa' else 'no processador'}")
            r = t.restante()
            self.l_fim.set_text(f"faltam {relogio(r)}" if r is not None else "começando…")
        elif estado == "feito":
            self.barra.set_fraction(1)
            so(self.barra, ("feito",), "feito")
            so(self.l_estado, ("fraco", "ok", "erro", "pct", "sub"), "ok")
            self.l_estado.set_text("Pronto")
            ic, cor = "object-select-symbolic", "ok"
            try:
                final = tamanho(os.path.getsize(t.destino))
            except OSError:
                final = "arquivo movido"
            txt = f"{os.path.basename(t.destino)} · {final} · em {relogio(t.fim - t.inicio)}"
            link, nota = "Abrir pasta", t.nota
        elif estado == "falhou":
            so(self.l_estado, ("fraco", "ok", "erro", "pct", "sub"), "erro")
            self.l_estado.set_text("Falhou")
            ic, cor, txt, link = "dialog-warning-symbolic", "erro", t.erro, "Detalhes"
        elif p:
            nota = p.aviso
            if p.tipo == "nada":
                ic, cor = "object-select-symbolic", "ok"
            elif p.tipo == "impossivel":
                ic, cor = "dialog-warning-symbolic", "aviso"
            elif p.tipo == "copiar":
                ic, cor = "audio-x-generic-symbolic", "ok"
            else:
                ic, cor = "media-playlist-shuffle-symbolic", "acao"
            txt = p.texto
            if p.previsto and p.tipo in ("copiar", "converter"):
                self.l_fim.set_text(("≈ " if p.exato or p.tipo == "copiar" else "até ") + tamanho(p.previsto))
            if estado == "fila":
                self.l_estado.set_text("Na fila")
            elif estado == "parado":
                self.l_estado.set_text("Parado")
        self.icone.set_from_icon_name(ic, Gtk.IconSize.MENU)
        self.icone.set_pixel_size(14)
        so(self.icone, self.CORES, cor)
        so(self.l_acao, self.CORES, cor)
        self.l_acao.set_text(txt)
        self.l_acao.set_tooltip_text(txt)
        self.l_nota.set_text(nota)
        self.l_nota.set_tooltip_text(nota)
        self.l_nota.set_visible(bool(nota))
        self.b_link.set_visible(bool(link))
        self.b_link.rotulo.set_text(link)
        self.b_tirar.set_tooltip_text("Parar este vídeo" if self.ocupado else "Tirar da lista")


# ---------------------------------------------------------------- janela
SAIDA = (
    ("formato", "Codec", [("auto", "Automático")] + [(f, N.NOMES[f]) for f in N.FORMATOS[1:]]),
    ("resolucao", "Resolução", [("0", "Original"), ("720", "720p"), ("1080", "1080p"), ("1440", "1440p"), ("2160", "4K")]),
    ("quadros", "Quadros", [("0", "Original")] + [(q, quadros(N.Fraction(q)) + " fps") for q in N.QUADROS[1:]]),
    ("cor", "Cor", [("auto", "Automática"), ("8", "8 bits"), ("10", "10 bits"), ("12", "12 bits")]),
    ("audio", "Áudio", [("auto", "Automático"), ("copiar", "Copiar o original"), ("pcm16", "PCM 16 bits"), ("pcm24", "PCM 24 bits")]),
    ("processamento", "Usar", [("auto", "O mais rápido"), ("placa", "Placa de vídeo"), ("cpu", "Processador"),
                               ("lento", "Processador, lento")]),
)
DICAS = {"formato": "No automático, o objetivo escolhe o codec",
         "resolucao": "Reduz ou amplia mantendo a proporção. Ampliar não cria detalhe novo",
         "cor": "DNxHR HQX e ProRes gravam 10 bits. 12 bits só em H.265 e AV1, no processador",
         "audio": "Copiar mantém o som como está. O Resolve não abre AAC no Linux",
         "processamento": "Lento comprime mais em AV1, H.265 e H.264. No AV1 usa o AOM e pode demorar muito"}
OBJETIVOS = (
    ("editar", "edit-cut-symbolic", "Editar", "Rápido e leve na edição: DNxHR ou só o áudio"),
    ("qualidade", "starred-symbolic", "Qualidade", "Qualidade máxima: ProRes, arquivos grandes"),
    ("menor", "package-x-generic-symbolic", "Compactar", "Arquivo menor, para guardar: AV1 ou H.265"),
    ("audio", "audio-x-generic-symbolic", "Só o áudio", "Corrige o áudio, e o vídeo fica intacto"),
)


def ler_cfg():
    try:
        with open(CONFIG, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


class Janela(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title=NOME, icon_name="gurim-converter")
        self.cfg = ler_cfg()
        self.op = self._opcoes_salvas()
        videos = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_VIDEOS) or os.path.expanduser("~")
        p = self.cfg.get("pasta")
        self.pasta = p if isinstance(p, str) and os.path.isdir(p) else os.path.join(videos, "Convertidos")
        self.cartoes, self.sis = [], None
        self.fila = N.Fila(lambda: GLib.idle_add(self._terminou))
        self._leitores = concurrent.futures.ThreadPoolExecutor(3)
        self._fonte = self._inibido = 0
        self._comeco = 0.0
        self._fechada = False
        cl(self, "gc")
        M.aplicar(self, CSS)
        M.ao_mudar(lambda *_: self.queue_draw())
        self.set_default_size(1180, 620)
        self.set_size_request(1040, 600)

        barra = Gtk.HeaderBar(show_close_button=True)
        barra.set_custom_title(Gtk.Box())
        barra.pack_start(cx(H, 10, marca(26), L(NOME, "titulo")))
        barra.pack_end(self._menu())
        self.i_placa = I("video-display-symbolic", 14, "fraco")
        self.l_placa = L("Verificando a placa…", "sub")
        barra.pack_end(cx(H, 6, self.i_placa, self.l_placa))
        barra.show_all()
        AP.preparar(self, barra, "gc", menus="motor")
        self.pilha = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=120)
        self.pilha.add_named(self._vazio(), "vazio")
        self.pilha.add_named(self._lista(), "lista")
        for lado in ("top", "bottom", "start", "end"):
            getattr(self.pilha, "set_margin_" + lado)(14)
        AP.adicionar(self, cx(H, 0, (self.pilha,), self._painel()))

        self.drag_dest_set(Gtk.DestDefaults.ALL, [], Gdk.DragAction.COPY)
        self.drag_dest_add_uri_targets()
        self.connect("drag-data-received", self._soltou)
        self.connect("drag-motion", lambda *_: self._realce(True))
        self.connect("drag-leave", lambda *_: self._realce(False))
        self.connect("key-press-event", self._tecla)
        self.connect("delete-event", self._fechar)
        self.show_all()
        self._mostrar()
        self._leitores.submit(self._sondar)

    # ------------------------------------------------ montagem
    def _opcoes_salvas(self):
        o, d = N.Opcoes(), self.cfg.get("opcoes")
        validos = {"edicao": ("gratuito", "studio"), "objetivo": N.OBJETIVOS, "formato": N.FORMATOS,
                   "resolucao": N.RESOLUCOES, "quadros": N.QUADROS, "cor": N.CORES,
                   "audio": N.AUDIOS, "processamento": N.PROCESSAMENTOS}
        for k, v in (d.items() if isinstance(d, dict) else ()):
            if v in validos.get(k, ()):
                setattr(o, k, v)
        return o

    def _menu(self):
        m = Gtk.Menu()
        for t, f in (("Adicionar vídeos…   Ctrl+O", self.escolher), ("Adicionar pasta…", self.escolher_pasta), (None, None),
                     ("Aparência da janela…", lambda: AP.dialogo(self)), (f"Sobre o {NOME}", self.sobre)):
            it = Gtk.MenuItem(label=t) if t else Gtk.SeparatorMenuItem()
            if f:
                it.connect("activate", lambda *_a, f=f: f())
            m.append(it)
        m.show_all()
        b = B(None, "open-menu-symbolic", "plano", dica="Menu", tipo=Gtk.MenuButton)
        b.set_popup(m)
        b.set_valign(Gtk.Align.CENTER)
        return b

    def _vazio(self):
        texto = cx(V, 2, L("Solte seus vídeos aqui", "grande"),
                   L("O app confere cada um e escolhe o caminho mais rápido.", "sub", quebra=True))
        texto.set_valign(Gtk.Align.CENTER)
        b = B("Escolher vídeos", "list-add-symbolic", ao=self.escolher)
        b.set_valign(Gtk.Align.CENTER)
        self.alvo_vazio = cx(H, 16, marca(44), (texto,), b, cs=("gc-soltar",))
        self.alvo_vazio.set_size_request(-1, 104)
        self.guia = {}
        linhas = cx(V, 8, cl(L("O QUE O SEU RESOLVE ABRE NO LINUX", "rotulo"), "secao"))
        for k, ic, cor, nome in (("abre", "object-select-symbolic", "ok", "Abre direto"),
                                 ("converte", "media-playlist-shuffle-symbolic", "acao", "Precisa converter"),
                                 ("audio", "audio-x-generic-symbolic", "aviso", "Só o áudio atrapalha"),
                                 ("placa", "video-display-symbolic", "fraco", "Neste computador")):
            self.guia[k] = L("", "sub", quebra=True)
            linhas.pack_start(cx(H, 13, I(ic, 18, cor), (cx(V, 2, L(nome, "nome"), self.guia[k]),), cs=("gc-card",)),
                              False, False, 0)
        for g in self.guia.values():
            g.set_max_width_chars(58)
        return cx(V, 6, self.alvo_vazio, linhas)

    def _guiar(self):
        """Mostra, sem vídeo na lista, o que este Resolve abre e o que esta placa grava."""
        le, studio = bool(self.sis and self.sis.le_av1), self.op.edicao == "studio"
        self.guia["abre"].set_text("DNxHR, ProRes, VP9" + (", AV1" if le else "") + (", H.264 e H.265 comuns" if studio else ""))
        self.guia["converte"].set_text(("H.264 de 10 bits e vídeos 4:2:2 ou 4:4:4" if studio else "H.264 e H.265, de câmera, celular e gravação de tela")
                                       + ("" if le else ", e também AV1"))
        self.guia["audio"].set_text("Som AAC: o app troca só o som, em segundos, sem mexer na imagem")
        nomes = [N.NOMES[f] for f in ("h264", "hevc", "av1") if self.sis and self.sis.da_placa(f)]
        self.guia["placa"].set_text("Verificando a placa de vídeo…" if not self.sis else
                                    f"A placa acelera {' e '.join(nomes)}; o resto usa o processador" if nomes else
                                    "Todas as conversões usam o processador")

    def _lista(self):
        self.l_total = L("", "rotulo")
        self.b_limpar = B("Limpar", ao=self.limpar)
        topo = cx(H, 8, (self.l_total,), B("Adicionar", "list-add-symbolic", ao=self.escolher), self.b_limpar)
        self.caixa = cx(V, 8)
        rol = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        rol.add(self.caixa)
        s = cx(H, 8, I("list-add-symbolic", 16, "fraco"), L("Solte mais vídeos aqui", "sub"))
        s.set_halign(Gtk.Align.CENTER)
        self.alvo_lista = cx(V, 0, s, cs=("gc-soltar",))
        self.l_geral, self.l_geral_t = L("", "nome"), L("", "mono")
        self.p_geral = Gtk.ProgressBar()
        geral = cx(V, 7, cx(H, 8, (self.l_geral,), self.l_geral_t), self.p_geral, cs=("gc-card",))
        self.rodape = Gtk.Stack()
        self.rodape.add_named(self.alvo_lista, "soltar")
        self.rodape.add_named(geral, "geral")
        return cx(V, 8, topo, (rol,), self.rodape)

    def _painel(self):
        p = cx(V, 6, L("MEU RESOLVE", "rotulo"))
        self.op_widgets = []
        seg = cl(Gtk.Box(homogeneous=True, valign=Gtk.Align.CENTER), "seg")
        seg.set_size_request(210, -1)
        self.op_widgets.append(seg)
        grupo = None
        for k, t in (("gratuito", "Gratuito"), ("studio", "Studio")):
            b = B(t, tipo=Gtk.RadioButton)
            b.set_mode(False)
            b.join_group(grupo)
            grupo = b
            b.set_active(self.op.edicao == k)
            b.connect("toggled", lambda b, k=k: b.get_active() and self._mudar("edicao", k))
            seg.pack_start(b, True, True, 0)
        self.l_edicao = L("", "sub", quebra=True)
        p.pack_start(cx(H, 12, seg, (self.l_edicao,)), False, False, 0)

        def titulo(texto, ao_lado):
            cab = cx(H, 10, L(texto, "rotulo"), (Gtk.Box(),), ao_lado)
            cab.set_margin_top(10)
            p.pack_start(cab, False, False, 0)

        self.l_objetivo = L("", "sub")
        titulo("OBJETIVO", self.l_objetivo)
        grupo, quatro = None, Gtk.Box(spacing=6, homogeneous=True)
        for k, ic, t, s in OBJETIVOS:
            b = cl(Gtk.RadioButton(), "objetivo")
            b.set_mode(False)
            b.join_group(grupo)
            grupo = b
            b.add(cx(H, 7, I(ic, 16), (L(t, "nome"),)))
            b.set_tooltip_text(s)
            b.set_active(self.op.objetivo == k)
            b.connect("toggled", lambda b, k=k: b.get_active() and self._mudar("objetivo", k))
            self.op_widgets.append(b)
            quatro.pack_start(b, True, True, 0)
        p.pack_start(quatro, False, False, 0)

        # predefinições: resolução e quadros num clique
        self.l_pronto = L("", "sub")
        titulo("PREDEFINIÇÃO", self.l_pronto)
        tabela, self.prontos = Gtk.Grid(row_spacing=6, column_spacing=6, column_homogeneous=True), {}
        fora = Gtk.RadioButton()                  # ativo quando a combinação não é uma predefinição
        self.prontos["outro"] = fora
        for v, tx, x, y, alto in [("0@0", "Original", 0, 0, 2)] + [
                (f"{r}@{q}", f"{'4K' if r == 2160 else f'{r}p'} · {q}", x, y, 1)
                for y, q in enumerate((30, 60)) for x, r in enumerate((720, 1080, 1440, 2160), 1)]:
            b = B(tx, None, "pronto", tipo=Gtk.RadioButton,
                  dica="Mantém a resolução e os quadros do vídeo" if v == "0@0" else tx.replace(" · ", " a ") + " quadros por segundo")
            b.set_mode(False)
            b.join_group(fora)
            b.connect("toggled", self._pronto, v)
            tabela.attach(b, x, y, 1, alto)
            self.prontos[v] = b
        self.op_widgets.append(tabela)
        p.pack_start(tabela, False, False, 0)

        self.b_padrao = B("Voltar ao automático", None, "link", ao=self._automatico)
        titulo("AJUSTES", self.b_padrao)
        grade = Gtk.Grid(row_spacing=6, column_spacing=10)
        self.combos = {}
        for i, (k, t, ops) in enumerate(SAIDA):
            c = Gtk.ComboBoxText(hexpand=True)
            for v, tx in ops:
                c.append(v, tx)
            c.set_active_id(str(getattr(self.op, k)))
            c.get_accessible().set_name(t)
            c.set_tooltip_text(DICAS.get(k))
            c.connect("changed", lambda c, k=k: self._mudar(k, int(c.get_active_id()) if k == "resolucao"
                                                            else c.get_active_id()))
            r = L(t, "sub")
            r.set_margin_start(8 * (i % 2))
            grade.attach(r, i % 2 * 2, i // 2, 1, 1)
            grade.attach(c, i % 2 * 2 + 1, i // 2, 1, 1)
            self.combos[k] = c
        self.op_widgets.append(grade)
        p.pack_start(grade, False, False, 0)
        self.rol = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)     # só rola com letra muito grande
        self.rol.add(p)

        self.l_pasta, self.l_livre = L("", "nome", fim=Pango.EllipsizeMode.START), L("", "sub")
        self.l_pasta.set_max_width_chars(16)     # caminho longo não pode alargar o painel
        self.b_pasta = B("Trocar", ao=self.escolher_destino)
        self.b_pasta.set_valign(Gtk.Align.CENTER)
        self.op_widgets.append(self.b_pasta)
        self.b_conv = B("Converter", "media-playback-start-symbolic", "principal", ao=self.converter)
        self.b_parar = B("Parar", "media-playback-stop-symbolic", "parar", ao=self.fila.parar)
        self.acao = Gtk.Stack()
        self.acao.add_named(self.b_conv, "converter")
        self.acao.add_named(self.b_parar, "parar")
        self.acao.set_size_request(212, -1)
        pasta = cx(H, 9, I("folder-symbolic", 16, "fraco"), (cx(V, 0, self.l_pasta, self.l_livre),), self.b_pasta, cs=("gc-card",))
        lado = cx(V, 7, (self.rol,), L("SALVAR EM", "rotulo"), cx(H, 8, (pasta,), self.acao), cs=("gc-painel",))
        lado.set_size_request(560, -1)
        lado.set_hexpand(False)      # os combos pedem largura; sem isto o painel rouba espaço da lista
        return lado

    # ------------------------------------------------ o que o PC sabe fazer
    def _sondar(self):
        sis = N.sondar()
        GLib.idle_add(self._sondou, sis)

    def _sondou(self, sis):
        self.sis = sis
        if not sis.ffmpeg:
            self.l_placa.set_text("FFmpeg não encontrado")
            so(self.i_placa, ("fraco", "ok", "aviso"), "aviso")
        else:
            usa = any(c.endswith(("nvenc", "qsv", "vaapi")) for c in sis.funciona)
            self.l_placa.set_text(sis.placa if usa else "Só processador")
            so(self.i_placa, ("fraco", "ok", "aviso"), "ok" if usa else "fraco")
            nomes = [N.NOMES[f] for f in ("h264", "hevc", "av1") if sis.da_placa(f)]
            self.l_placa.set_tooltip_text("A placa grava: " + ", ".join(nomes) if usa else
                                          "Nenhum formato da placa de vídeo funcionou no teste")
        self._replanejar()
        return False

    # ------------------------------------------------ lista
    def escolher(self):
        d = Gtk.FileChooserNative.new("Adicionar vídeos", self, Gtk.FileChooserAction.OPEN, "Adicionar", "Cancelar")
        d.set_select_multiple(True)
        f = Gtk.FileFilter()
        f.set_name("Vídeos")
        for e in sorted(N.EXTENSOES):
            f.add_pattern("*." + e)
            f.add_pattern("*." + e.upper())
        t = Gtk.FileFilter()
        t.set_name("Todos os arquivos")
        t.add_pattern("*")
        d.add_filter(f)
        d.add_filter(t)
        if d.run() == Gtk.ResponseType.ACCEPT:
            self.adicionar(d.get_filenames())
        d.destroy()

    def _pasta(self, titulo, atual=None):
        d = Gtk.FileChooserNative.new(titulo, self, Gtk.FileChooserAction.SELECT_FOLDER, "Escolher", "Cancelar")
        if atual and os.path.isdir(atual):
            d.set_current_folder(atual)
        r = d.get_filename() if d.run() == Gtk.ResponseType.ACCEPT else None
        d.destroy()
        return r

    def escolher_pasta(self):
        p = self._pasta("Adicionar os vídeos de uma pasta")
        if p:
            self.adicionar([p])

    def escolher_destino(self):
        p = self._pasta("Onde salvar os vídeos convertidos", self.pasta)
        if p:
            self.pasta = p
            self._salvar_cfg()
            self._mostrar()

    def _soltou(self, _w, ctx, _x, _y, dados, _i, tempo):
        cs = [Gio.File.new_for_uri(u).get_path() for u in dados.get_uris()]
        self.adicionar([c for c in cs if c])
        self._realce(False)

    def _realce(self, sim):
        for w in (self.alvo_vazio, self.alvo_lista):
            so(w, ("sobre",), *(["sobre"] if sim else []))
        return False

    def adicionar(self, caminhos):
        novos = []
        for c in caminhos:
            c = os.path.abspath(c)
            if os.path.isdir(c):       # só os vídeos desta pasta, sem entrar nas de dentro
                try:
                    novos += sorted(e.path for e in os.scandir(c) if e.is_file() and not e.name.startswith(".")
                                    and os.path.splitext(e.name)[1].lower().lstrip(".") in N.EXTENSOES)
                except OSError:
                    pass
            else:
                novos.append(c)
        ja = {k.caminho: k for k in self.cartoes}
        for c in novos:
            k = ja.get(c)
            if k:                      # adicionar de novo um que já terminou: volta para a lista
                if k.trabalho and not k.ocupado:
                    k.trabalho = None
                continue
            k = ja[c] = Cartao(self, c)
            self.cartoes.append(k)
            self.caixa.pack_start(k, False, False, 0)
            self._leitores.submit(self._ler, k)
        self._mostrar()

    def _ler(self, k):
        if self._fechada or k not in self.cartoes:
            return
        try:
            m = N.analisar(k.caminho)
        except N.ErroDeMidia as e:
            GLib.idle_add(self._leu, k, None, str(e))
            return
        except Exception as e:         # arquivo estranho não pode deixar o cartão em "Lendo" para sempre
            GLib.idle_add(self._leu, k, None, f"Não consegui ler este arquivo ({type(e).__name__})")
            return
        GLib.idle_add(self._leu, k, m, "")
        png = N.miniatura(m)
        if png:
            GLib.idle_add(k.por_miniatura, png)

    def _leu(self, k, m, erro):
        k.midia, k.erro = m, erro
        if m and self.sis:
            k.plano = N.planejar(m, self.op, self.sis)
        k.quadro.queue_draw()
        self._mostrar()
        return False

    def tirar(self, k):
        if k.ocupado:
            self.fila.parar(k.trabalho)
            self._mostrar()
            return
        self.cartoes.remove(k)
        k.destroy()
        self._mostrar()

    def limpar(self):
        for k in [k for k in self.cartoes if not k.ocupado]:
            self.cartoes.remove(k)
            k.destroy()
        self._mostrar()

    # ------------------------------------------------ escolhas
    def _mudar(self, chave, valor):
        if getattr(self.op, chave) == valor:
            return
        setattr(self.op, chave, valor)
        self._salvar_cfg()
        self._replanejar()

    def _pronto(self, b, v):
        if b.get_active():
            r, q = v.split("@")
            self.combos["resolucao"].set_active_id(r)
            self.combos["quadros"].set_active_id(q)

    def _automatico(self):
        for k, _t, ops in SAIDA:
            self.combos[k].set_active_id(ops[0][0])

    def _replanejar(self):
        if self.sis:
            for k in self.cartoes:
                if k.midia and not k.ocupado:
                    k.plano = N.planejar(k.midia, self.op, self.sis)
        self._mostrar()

    def _salvar_cfg(self):
        self.cfg.update(opcoes=vars(self.op), pasta=self.pasta)
        try:
            os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
            with open(CONFIG + ".novo", "w", encoding="utf-8") as f:
                json.dump(self.cfg, f, ensure_ascii=False, indent=1)
            os.replace(CONFIG + ".novo", CONFIG)
        except OSError:
            pass

    # ------------------------------------------------ converter
    def converter(self):
        ks = [k for k in self.cartoes if k.aberto]
        if self.fila.rodando or not ks:
            return
        falta_mb = sum(k.plano.previsto for k in ks if k.plano.exato or k.plano.tipo == "copiar") - (self._livre() or 1e18)
        if falta_mb > 0 and not self._perguntar(
                "Pode faltar espaço", f"Os vídeos devem ocupar {tamanho(falta_mb)} a mais do que há livre nesta pasta. "
                "O app para no vídeo que não couber.", "Converter assim mesmo"):
            return
        for k in ks:
            k.trabalho = N.Trabalho(k.midia, k.plano, self.pasta)
        self._comeco = time.monotonic()
        self.fila.iniciar([k.trabalho for k in ks])
        self._inibido = self.get_application().inhibit(
            self, Gtk.ApplicationInhibitFlags.SUSPEND | Gtk.ApplicationInhibitFlags.LOGOUT, "Convertendo vídeos")
        self._fonte = GLib.timeout_add(250, self._andar)
        self._mostrar()

    def _andar(self):
        for k in self.cartoes:
            k.atualizar()
        ts = self.fila.trabalhos
        f, prontos = self.fila.fracao(), sum(t.estado == "feito" for t in ts)
        passou = time.monotonic() - self._comeco
        self.l_geral.set_text(f"{prontos} de {len(ts)} prontos")
        self.p_geral.set_fraction(min(f, 1))
        self.l_geral_t.set_text(f"faltam {falta(passou * (1 - f) / f)}" if f > 0.02 and passou > 3 else "calculando…")
        return True

    def _terminou(self):
        if self._fonte:
            GLib.source_remove(self._fonte)
            self._fonte = 0
        if self._inibido:
            self.get_application().uninhibit(self._inibido)
            self._inibido = 0
        if self._fechada:
            self.destroy()
            return False
        self._mostrar()
        ts = self.fila.trabalhos
        ok, ruins = sum(t.estado == "feito" for t in ts), sum(t.estado == "falhou" for t in ts)
        if (ok or ruins) and not self.is_active():
            n = Gio.Notification.new("Conversão terminada" if not ruins else "Conversão terminada com falhas")
            n.set_body(f"{ok} {'pronto' if ok == 1 else 'prontos'}" + (f", {ruins} com falha" if ruins else ""))
            self.get_application().send_notification("fim", n)
        return False

    def _livre(self):
        p = self.pasta
        while p and not os.path.isdir(p):
            p = os.path.dirname(p)
        try:
            return N._livre(p or "/")
        except OSError:
            return None

    # ------------------------------------------------ tela
    def _mostrar(self):
        roda = self.fila.rodando
        for k in self.cartoes:
            k.atualizar()
        self.pilha.set_visible_child_name("lista" if self.cartoes else "vazio")
        n, dur = len(self.cartoes), sum(k.midia.duracao for k in self.cartoes if k.midia)
        self.l_total.set_text(f"{n} VÍDEO{'S' if n != 1 else ''} · {relogio(dur)}")
        abertos = sum(k.aberto for k in self.cartoes)
        lendo = any(not k.midia and not k.erro for k in self.cartoes) or (self.cartoes and not self.sis)
        self.b_conv.rotulo.set_text("Lendo os vídeos…" if lendo else "Converter" if not abertos else
                                    f"Converter {abertos} vídeo{'s' if abertos != 1 else ''}")
        self.b_conv.set_sensitive(bool(abertos) and not lendo and not roda)
        self.acao.set_visible_child_name("parar" if roda else "converter")
        self.rodape.set_visible_child_name("geral" if roda else "soltar")
        for w in self.op_widgets:
            w.set_sensitive(not roda)
        self.l_edicao.set_text("No Linux, o gratuito não abre H.264, H.265 nem áudio AAC." if self.op.edicao == "gratuito"
                               else "No Linux, o Studio abre H.264 e H.265, mas não o áudio AAC.")
        self.l_objetivo.set_text(next(s for k, _i, _t, s in OBJETIVOS if k == self.op.objetivo))
        self.b_padrao.set_sensitive(not roda and any(str(getattr(self.op, k)) != ops[0][0] for k, _t, ops in SAIDA))
        v = f"{self.op.resolucao}@{self.op.quadros}"
        self.prontos[v if v in self.prontos else "outro"].set_active(True)
        self.l_pronto.set_text("resolução · quadros por segundo" if v in self.prontos else "personalizada nos ajustes")
        self._guiar()
        casa = os.path.expanduser("~") + "/"
        self.l_pasta.set_text(self.pasta[len(casa):] if self.pasta.startswith(casa) else self.pasta)
        self.l_pasta.set_tooltip_text(self.pasta)
        livre = self._livre()
        self.l_livre.set_text(f"{tamanho(livre)} livres" if livre is not None else "Pasta indisponível")
        if roda:
            self._andar()

    def _tecla(self, _w, ev):
        if ev.state & Gdk.ModifierType.CONTROL_MASK and ev.keyval in (Gdk.KEY_o, Gdk.KEY_O):
            self.escolher()
            return True
        return False

    # ------------------------------------------------ janelas pequenas
    def _perguntar(self, titulo, texto, sim):
        d = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.QUESTION, text=titulo,
                              secondary_text=texto)
        d.add_buttons("Cancelar", Gtk.ResponseType.CANCEL, sim, Gtk.ResponseType.OK)
        r = d.run()
        d.destroy()
        return r == Gtk.ResponseType.OK

    def detalhes(self, t):
        d = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.WARNING,
                              buttons=Gtk.ButtonsType.CLOSE, text=t.erro,
                              secondary_text=(t.registro or "O FFmpeg não deixou mensagem.")[-1500:])
        d.get_message_area().foreach(lambda w: isinstance(w, Gtk.Label) and w.set_selectable(True))
        d.run()
        d.destroy()

    def mostrar_na_pasta(self, caminho):
        uri = Gio.File.new_for_path(caminho).get_uri()

        def fim(con, res):
            try:
                con.call_finish(res)
            except GLib.Error:
                try:
                    Gio.AppInfo.launch_default_for_uri(Gio.File.new_for_path(os.path.dirname(caminho)).get_uri(), None)
                except GLib.Error:
                    pass
        con = Gio.bus_get_sync(Gio.BusType.SESSION)
        con.call("org.freedesktop.FileManager1", "/org/freedesktop/FileManager1", "org.freedesktop.FileManager1",
                 "ShowItems", GLib.Variant("(ass)", ([uri], "")), None, Gio.DBusCallFlags.NONE, 8000, None, fim)

    def sobre(self):
        d = Gtk.AboutDialog(transient_for=self, modal=True, program_name=NOME, version=VERSAO,
                            logo_icon_name="gurim-converter", website="https://github.com/eritongrnascimento-svg/gurim-converter",
                            comments="Prepara vídeos para o DaVinci Resolve no Linux. Usa o FFmpeg.\n"
                                     "Formatos aceitos conforme a lista oficial do Resolve 20. Este app não tem ligação "
                                     "com a Blackmagic Design.",
                            copyright="© 2026 Ériton Nascimento e equipe do Gurim OS",
                            license_type=Gtk.License.GPL_3_0, authors=["Ériton Nascimento"])
        d.run()
        d.destroy()

    def _fechar(self, *_):
        if self.fila.rodando:
            if not self._perguntar("Parar a conversão?", "Os vídeos já prontos ficam salvos. O que está no meio é descartado.",
                                   "Parar e fechar"):
                return True
            if self.fila.rodando:      # espera o ffmpeg sair e apagar o provisório; _terminou() fecha
                self._fechada = True
                self.hide()
                self.fila.parar()
                return True
        self._fechada = True
        self._leitores.shutdown(wait=False, cancel_futures=True)
        return False


class Aplicacao(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_OPEN)
        self.janela = None

    def do_startup(self):
        Gtk.Application.do_startup(self)
        GLib.set_application_name(NOME)
        Gtk.Window.set_default_icon_name("gurim-converter")

    def do_activate(self):
        if not self.janela:
            self.janela = Janela(self)
            self.janela.connect("destroy", lambda *_: setattr(self, "janela", None))
        self.janela.present()

    def do_open(self, arquivos, _n, _dica):
        self.do_activate()
        self.janela.adicionar([f.get_path() for f in arquivos if f.get_path()])
