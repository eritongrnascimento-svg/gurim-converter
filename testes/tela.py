"""Abre a janela de verdade num monitor falso (Broadway), usa os botões e salva imagens. Rodar por tela.sh."""
import os, sys, time, traceback
AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(AQUI, "../fonte/usr/lib/gurim-converter"), "/usr/lib/gurim"]
import cairo, gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk
import janela as J, motor as N
SAI, VID, TEMA = sys.argv[1], sys.argv[2], os.environ["GURIM_TEMA"]
app = J.Aplicacao(); falhas = []


def ok(c, t):
    print(("ok    " if c else "FALHA ") + t)
    if not c: falhas.append(t)


def foto(n, w=None):
    w = w or app.janela
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, w.get_allocated_width(), w.get_allocated_height())
    w.draw(cairo.Context(s)); s.write_to_png(f"{SAI}/{n}-{TEMA}.png")


def ate(cond, lim=60):
    fim = time.time() + lim
    while time.time() < fim:
        if cond(): return True
        yield_()
    return False


def yield_():
    Gtk.main_iteration_do(False); time.sleep(0.005)


def calma(s=0.5):
    f = time.time() + s
    while time.time() < f: yield_()


def roteiro():
    try:
        j = app.janela
        calma(1); foto("vazio")
        a = j.rol.get_vadjustment(); ok(a.get_upper() <= a.get_page_size(), f"nada para rolar ({a.get_upper():.0f} de {a.get_page_size():.0f})")
        l, h = j.get_size(); ok(l > h * 1.6, f"abre em paisagem ({l}x{h})"); j.resize(1040, 600); calma(.5); foto("minima")
        ok(a.get_upper() <= a.get_page_size(), f"nem no tamanho mínimo ({a.get_upper():.0f} de {a.get_page_size():.0f})"); j.resize(l, h); calma(.5)
        ok(not j.b_conv.get_sensitive(), "sem vídeo, Converter fica apagado")
        j.adicionar([VID])
        ok(ate(lambda: j.sis and all(k.midia or k.erro for k in j.cartoes)), "leu todos os vídeos")
        calma(1.2); foto("fila")
        k = {os.path.basename(c.caminho): c for c in j.cartoes}
        print([(n, c.l_acao.get_text(), c.l_fim.get_text()) for n, c in k.items()])
        ok(k["quebrado.mp4"].erro != "", "arquivo quebrado mostra o motivo")
        ok("3 vídeos" in j.b_conv.rotulo.get_text(), "botão conta 3 vídeos: " + j.b_conv.rotulo.get_text())
        j.op_widgets[0].get_children()[1].set_active(True); calma(0.2)
        ok(k["Abertura do canal.mp4"].plano.tipo == "copiar", "Studio: H.264 só troca o áudio")
        j.prontos["2160@60"].clicked(); j.combos["formato"].set_active_id("hevc"); j.combos["cor"].set_active_id("10"); calma(0.5); foto("avancado")
        ok((j.op.resolucao, j.op.quadros, j.prontos["2160@60"].get_active()) == (2160, "60", True), "predefinição 4K 60 vale")
        ok(k["Abertura do canal.mp4"].plano.texto == "Converter para H.265, 10 bits em 4K (ampliado), 60 fps", k["Abertura do canal.mp4"].plano.texto)
        j.combos["quadros"].set_active_id("24"); calma(.1); ok(j.prontos["outro"].get_active(), "combinação livre vira personalizada")
        ok(j.b_padrao.get_sensitive() and k["Abertura do canal.mp4"].plano.tipo == "converter", "ajuste de saída vale")
        j.b_padrao.clicked(); j.op_widgets[0].get_children()[0].set_active(True); calma(0.4)
        ok(k["Abertura do canal.mp4"].plano.formato == "dnxhr_hq", "voltar ao automático")
        j.b_conv.clicked()
        ok(ate(lambda: any(c.trabalho and c.trabalho.fracao > .35 and c.trabalho.restante() for c in j.cartoes)), "está convertendo")
        calma(0.4); foto("convertendo")
        ok(not j.b_pasta.get_sensitive(), "opções travadas durante a conversão")
        maior = 0; a = time.time()
        while j.fila.rodando and time.time() - a < 90:
            t0 = time.time(); Gtk.main_iteration_do(False); maior = max(maior, time.time() - t0); time.sleep(0.002)
        calma(0.5); foto("fim")
        ok(maior < 0.15, f"janela não trava durante a conversão (maior pausa {maior * 1000:.0f} ms)")
        ok(all(c.trabalho.estado == "feito" for c in j.cartoes if c.trabalho), "todos prontos")
        ok(j._fonte == 0 and j._inibido == 0, "vigia e bloqueio de suspensão soltos")
        ok(not j.b_conv.get_sensitive(), "nada mais a converter")
        c = k["Abertura do canal.mp4"]; j.adicionar([c.caminho]); calma(0.2)
        ok(c.aberto, "adicionar de novo permite converter outra vez")
        j.b_conv.clicked(); ate(lambda: c.trabalho and c.trabalho.fracao > .1); j.b_parar.clicked()
        ok(ate(lambda: not j.fila.rodando, 12) and c.trabalho.estado == "parado", "Parar funciona"); calma(0.3)
        ok(not [x for x in os.listdir(j.pasta) if "parcial" in x], "nenhum provisório sobrou")
        ok(c.aberto and j.b_conv.get_sensitive(), "parado pode recomeçar")
        n = len(j.cartoes); c.b_tirar.clicked(); ok(len(j.cartoes) == n - 1, "tirar da lista")
        j.b_limpar.clicked(); calma(0.4); ok(j.pilha.get_visible_child_name() == "vazio", "limpar")
        # fechar no meio
        j.adicionar([c.caminho]); ate(lambda: j.b_conv.get_sensitive()); j.b_conv.clicked()
        ate(lambda: j.cartoes[0].trabalho and j.cartoes[0].trabalho.fracao > .05); pasta = j.pasta
        ok(j.cartoes[0].get_allocated_width() > 520, "lista com espaço"); j._perguntar = lambda *a: True; j.close()
        ok(ate(lambda: app.janela is None, 12), "fechar no meio para e fecha")
        ok(not [x for x in os.listdir(pasta) if "parcial" in x], "fechar não deixa provisório")
    except Exception:
        traceback.print_exc(); falhas.append("exceção")
    print("falhas =", len(falhas)); sys.stdout.flush(); os._exit(bool(falhas))


app.connect_after("activate", lambda *_: GLib.idle_add(roteiro))
app.run([])
