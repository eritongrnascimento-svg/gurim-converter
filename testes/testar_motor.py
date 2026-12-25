"""Testes do motor com vídeos gerados. Uso: python3 -I -B testar_motor.py [PASTA_DE_TRABALHO]
A pasta de trabalho é temporária e some no fim."""
import json, os, shutil, subprocess, sys, tempfile, threading, time, unittest
from dataclasses import replace
AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, "..", "fonte", "usr", "lib", "gurim-converter"))
import motor as N

T = tempfile.mkdtemp(prefix="trabalho-", dir=sys.argv.pop(1) if len(sys.argv) > 1 else AQUI)
LINUX = tempfile.mkdtemp(prefix="gurim-teste-")   # /tmp: aceita qualquer nome
SIS = N.sondar()
FAKE = N.Sistema(placa="X", nvidia=True, le_av1=True, funciona=frozenset(set(N.DE_CPU) | {"hevc_nvenc", "h264_nvenc"}))
O = N.Opcoes


def gerar(nome, v, a=("-c:a", "aac"), tam="640x360", taxa="30", dur=2, ent=(), audios=1):
    c = os.path.join(T, nome)
    os.makedirs(os.path.dirname(c), exist_ok=True)
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s={tam}:r={taxa}:d={dur}"]
    if audios:
        cmd += ["-f", "lavfi", "-i", f"sine=f=440:r=48000:d={dur}"]
    cmd += ["-map", "0:v"] + ["-map", "1:a"] * audios + [*v, *(a if audios else ()), "file:" + c]
    subprocess.run(cmd, check=True, stderr=subprocess.DEVNULL)
    return N.analisar(c)


X264 = ("-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p")
AV1 = ("-c:v", "libsvtav1", "-preset", "12", "-pix_fmt", "yuv420p")


def rodar(*ts, parar=None, limite=120):
    fim = threading.Event()
    f = N.Fila(fim.set)
    f.iniciar(ts)
    if parar:
        parar(f)
    assert fim.wait(limite), "a fila não terminou"
    return f


def converter(m, op=None, sis=None, pasta=None):
    pasta = pasta or os.path.join(T, "saida")
    t = N.Trabalho(m, N.planejar(m, op or O(), sis or SIS), pasta)
    rodar(t)
    return t


def parciais():
    return [x for _, _, fs in os.walk(T) for x in fs if "parcial" in x]


class Decisoes(unittest.TestCase):
    def m(self, codec="h264", audio="aac", ext="mp4", **k):
        base = dict(tamanho=10**7, duracao=10.0, codec=codec, largura=1920, altura=1080, fps=N.Fraction(60),
                    pix="yuv420p", ext=ext, audios=[{"codec": audio, "canais": 2, "taxa": 48000, "bits": 0}])
        base.update(k)
        return N.Midia("/x/v." + ext, **base)

    def plano(self, m, sis=FAKE, **o):
        return N.planejar(m, O(**o), sis)

    def test_gratuito_converte_h264(self):
        p = self.plano(self.m())
        self.assertEqual((p.tipo, p.formato, p.ext), ("converter", "dnxhr_hq", "mov"))

    def test_studio_so_troca_audio(self):
        p = self.plano(self.m(), edicao="studio")
        self.assertEqual((p.tipo, p.ext), ("copiar", "mov"))

    def test_studio_nao_confia_em_422(self):
        self.assertEqual(self.plano(self.m(croma="422", bits=10), edicao="studio").tipo, "converter")

    def test_av1(self):
        self.assertEqual(self.plano(self.m("av1", ext="mkv")).tipo, "copiar")
        self.assertEqual(self.plano(self.m("av1", "flac")).tipo, "nada")
        p = self.plano(self.m("av1", ext="mkv"), sis=replace(FAKE, le_av1=False))
        self.assertEqual(p.tipo, "converter")

    def test_prores_pronto(self):
        for o in ("editar", "qualidade", "audio"):
            self.assertEqual(self.plano(self.m("prores", "pcm_s16le", "mov"), objetivo=o).tipo, "nada", o)

    def test_webm_troca_embalagem(self):
        p = self.plano(self.m("vp9", "opus", "webm"))
        self.assertEqual((p.tipo, p.ext), ("copiar", "mp4"))

    def test_10_bits_444_alfa(self):
        self.assertEqual(self.plano(self.m("hevc", bits=10)).formato, "dnxhr_hqx")
        self.assertEqual(self.plano(self.m(croma="444")).formato, "dnxhr_444")
        self.assertEqual(self.plano(self.m("png", alfa=True, croma="444")).formato, "prores_4444")

    def test_objetivos(self):
        self.assertEqual(self.plano(self.m("av1"), objetivo="qualidade").formato, "prores_hq")
        self.assertEqual(self.plano(self.m(), objetivo="menor").formato, "av1")
        p = self.plano(self.m(), objetivo="menor", edicao="studio")
        self.assertEqual((p.formato, p.faixa), ("hevc", "placa"))
        p = self.plano(self.m(), objetivo="audio")
        self.assertEqual(p.tipo, "copiar")
        self.assertIn("não abre", p.aviso)
        self.assertEqual(self.plano(self.m(audios=[]), objetivo="audio").tipo, "impossivel")

    def test_resolucao_mantem_proporcao(self):
        self.assertEqual(N._medida(self.m(largura=3440, altura=1440), 1080), (2580, 1080))
        self.assertEqual(N._medida(self.m(largura=1080, altura=1920), 720), (720, 1280))
        self.assertEqual(N._medida(self.m(largura=1280, altura=720), 1080), (1920, 1080))
        self.assertEqual(self.plano(self.m("prores", "pcm_s16le", "mov"), resolucao=720).tipo, "converter")

    def test_processamento_cpu(self):
        p = self.plano(self.m(), formato="h264", processamento="cpu")
        self.assertEqual([t[0] for t in p.tentativas], ["processador"])

    def test_quadros_variaveis(self):
        m = self.m(variavel=True, fps=N.Fraction("59.83"))
        self.assertIn("60000/1001", " ".join(self.plano(m).tentativas[0][2]))


    def test_cor(self):
        def pix(**o):
            p = self.plano(self.m(), **o)
            return p, " ".join(p.tentativas[-1][2])
        self.assertEqual(self.plano(self.m(), cor="10").formato, "dnxhr_hqx")
        self.assertEqual(self.plano(self.m("hevc", bits=10), cor="8").formato, "dnxhr_hq")
        self.assertIn("8 bits", self.plano(self.m(), formato="dnxhr_sq", cor="10").aviso)
        for f, c, x in (("hevc", "12", "yuv420p12le"), ("av1", "12", "libaom-av1"), ("av1", "10", "yuv420p10le"), ("h264", "10", "yuv420p10le")):
            p, t = pix(formato=f, cor=c)
            self.assertIn(x, t)
            self.assertIn(f"{c} bits", p.texto)
        self.assertEqual([t[0] for t in self.plano(self.m(), formato="hevc", cor="12").tentativas], ["processador"])
        p = self.plano(self.m(), formato="hevc", cor="10")         # 8 para 10 bits: a leitura direta na placa sairia em 8
        self.assertTrue(all("p010le" in t[2] for t in p.tentativas if t[0] == "placa"))
        self.assertEqual(self.plano(self.m("prores", "pcm_s16le", "mov", bits=10), cor="8").tipo, "converter")

    def test_audio_copiado(self):
        p = self.plano(self.m(), audio="copiar")
        self.assertIn("copy", p.tentativas[0][2])
        self.assertEqual(p.aviso, N.MUDO)
        self.assertEqual(self.plano(self.m(audio="opus"), audio="copiar", formato="hevc").ext, "mp4")
        self.assertEqual(self.plano(self.m(audio="vorbis"), audio="copiar", formato="hevc").ext, "mkv")
        p = self.plano(self.m(audio="opus"), audio="copiar")
        self.assertIn("pcm_s16le", p.tentativas[0][2])
        self.assertNotIn("copy", self.plano(self.m(), audio="copiar", objetivo="audio").tentativas[0][2][2:])

    def test_presets_do_lwc_pro(self):
        for r in (720, 1080, 1440, 2160):
            for q in ("30", "60"):
                for f in ("av1", "h264", "hevc", "prores_hq", "dnxhr_hq"):
                    p = self.plano(self.m(fps=N.Fraction(24)), resolucao=r, quadros=q, formato=f)
                    t = " ".join(p.tentativas[-1][2])
                    self.assertIn(f"-r {q}", t)
                    if r != 1080:
                        self.assertIn(f"scale={r * 16 // 9}:{r}", t)


class Conversoes(unittest.TestCase):
    def test_cor_resolucao_e_audio_de_verdade(self):
        m = gerar("espec.mp4", X264)
        for f, c, pix in (("hevc", "8", 8), ("hevc", "10", 10), ("hevc", "12", 12), ("av1", "8", 8), ("av1", "10", 10), ("av1", "12", 12),
                          ("h264", "8", 8), ("h264", "10", 10), ("prores_hq", "10", 10), ("dnxhr_hqx", "10", 10)):
            with self.subTest(f"{f} {c}"):
                t = converter(m, O(formato=f, cor=c, audio="copiar", resolucao=720, quadros="60"))
                r = self.bom(t, "dnxhd" if f in N._DNX else "prores" if f in N._PRORES else f, "aac")
                self.assertEqual((r.bits, r.largura, r.altura, r.fps), (pix, 1280, 720, 60))
        for f in ("av1", "hevc", "h264"):
            self.bom(converter(m, O(formato=f, processamento="lento")), f)
        v = gerar("vorbis.mkv", X264, ("-c:a", "libvorbis"))
        self.assertTrue(self.bom(converter(v, O(formato="hevc", audio="copiar")), "hevc", "vorbis"))

    def bom(self, t, codec, audio=None):
        self.assertEqual(t.estado, "feito", (t.erro, t.registro))
        r = N.analisar(t.destino)
        self.assertEqual(r.codec, codec)
        if audio:
            self.assertEqual({a["codec"] for a in r.audios}, {audio})
        self.assertAlmostEqual(r.duracao, t.midia.duracao, delta=0.15)
        self.assertEqual(parciais(), [])
        return r

    def test_todos_os_formatos(self):
        m = gerar("base.mp4", X264)
        for f in N.FORMATOS[1:]:
            with self.subTest(f):
                t = converter(m, O(formato=f))
                r = self.bom(t, "dnxhd" if f in N._DNX else "prores" if f in N._PRORES else f)
                self.assertEqual((r.largura, r.altura), (640, 360))

    def test_dnxhr_tamanho_previsto(self):
        for tam, taxa in (("1920x1080", "60"), ("1366x768", "24000/1001")):
            t = converter(gerar(f"p{tam}.mp4", X264, tam=tam, taxa=taxa))
            self.bom(t, "dnxhd", "pcm_s16le")
            real = os.path.getsize(t.destino)
            self.assertLess(abs(real - t.plano.previsto) / real, 0.03, (tam, real, t.plano.previsto))

    def test_copias(self):
        av1 = gerar("av1.mkv", AV1)
        self.bom(converter(av1, sis=replace(SIS, le_av1=True)), "av1", "flac")
        self.bom(converter(av1, sis=replace(SIS, le_av1=False)), "dnxhd")    # sem placa que leia AV1, o Resolve não abre
        self.bom(converter(gerar("h.mp4", X264), O(edicao="studio")), "h264", "pcm_s16le")
        self.bom(converter(gerar("h5.mkv", ("-c:v", "libx265", "-preset", "ultrafast", "-pix_fmt", "yuv420p10le")),
                           O(edicao="studio")), "hevc", "pcm_s16le")
        self.bom(converter(gerar("v.webm", ("-c:v", "libvpx-vp9", "-cpu-used", "8", "-deadline", "realtime"),
                                 ("-c:a", "libopus"))), "vp9", "flac")

    def test_copia_nao_altera_a_imagem(self):
        def md5(c):
            return subprocess.run(["ffmpeg", "-v", "error", "-i", c, "-map", "0:V:0", "-f", "md5", "-"],
                                  capture_output=True, text=True).stdout
        t = converter(gerar("igual.mkv", AV1), sis=replace(SIS, le_av1=True))
        self.assertEqual(md5(t.midia.caminho), md5(t.destino))

    def test_varias_faixas_e_51(self):
        self.assertEqual(len(self.bom(converter(gerar("obs.mkv", X264, audios=4)), "dnxhd").audios), 4)
        m = gerar("51.mkv", X264, ("-ac", "6", "-c:a", "ac3"))
        self.assertEqual(self.bom(converter(m, O(objetivo="menor")), "av1").audios[0]["canais"], 6)
        self.assertEqual(self.bom(converter(m), "dnxhd").audios[0]["canais"], 6)

    def test_sem_audio_impar_minusculo(self):
        self.bom(converter(gerar("mudo.mp4", X264, audios=0)), "dnxhd")
        impar = gerar("impar.mkv", ("-c:v", "ffv1", "-pix_fmt", "yuv444p"), tam="641x361")
        r = self.bom(converter(impar, O(formato="dnxhr_hq")), "dnxhd")
        self.assertEqual((r.largura, r.altura), (640, 360))
        self.bom(converter(gerar("mini.mp4", X264, tam="160x90")), "prores")

    def test_girado(self):
        m = gerar("deitado.mp4", X264)
        c = os.path.join(T, "girado.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-display_rotation", "90", "-i", m.caminho, "-c", "copy", c], check=True)
        g = N.analisar(c)
        self.assertEqual((g.largura, g.altura, g.girado), (360, 640, True))
        for o, lado in ((O(), 360), (O(formato="hevc"), 360), (O(formato="h264", resolucao=720), 720)):
            r = N.analisar(converter(g, o).destino)
            self.assertEqual((r.largura, r.altura), (lado, lado * 16 // 9))

    def test_transparencia(self):
        c = os.path.join(T, "alfa.mov")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                        "color=red@0.5:s=320x240:r=30:d=1,format=rgba", "-c:v", "png", c], check=True)
        m = N.analisar(c)
        self.assertTrue(m.alfa)
        t = converter(m)
        r = self.bom(t, "prores")
        self.assertTrue(r.alfa, r.pix)
        q = subprocess.run(["ffmpeg", "-v", "error", "-i", t.destino, "-frames:v", "1", "-pix_fmt", "rgba", "-f",
                            "rawvideo", "-"], capture_output=True).stdout[:4]
        self.assertTrue(abs(q[3] - 128) < 6 and q[0] > 245 and q[1] < 10, list(q))

    def test_cor_de_rgb(self):
        c = os.path.join(T, "verde.mov")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=0x20C040:s=320x240:r=30:d=1,format=rgb24",
                        "-c:v", "png", c], check=True)
        t = converter(N.analisar(c), O(formato="dnxhr_hq"))
        self.bom(t, "dnxhd")
        q = subprocess.run(["ffmpeg", "-v", "error", "-i", t.destino, "-frames:v", "1", "-vf",
                            "scale=in_color_matrix=bt709:in_range=tv", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"],
                           capture_output=True).stdout[:3]
        self.assertTrue(all(abs(a - b) <= 4 for a, b in zip(q, (0x20, 0xC0, 0x40))), list(q))

    def test_quadros_e_entrelacado(self):
        m = gerar("sessenta.mp4", X264, taxa="60")
        for o in (O(quadros="30"), O(formato="hevc", quadros="30")):
            r = N.analisar(converter(m, o).destino)
            self.assertAlmostEqual(float(r.fps), 30, places=1)
        e = gerar("tv.mpg", ("-vf", "setfield=tff", "-c:v", "mpeg2video", "-flags", "+ilme+ildct", "-b:v", "4M"),
                  ("-c:a", "mp2"), tam="720x576", taxa="25")
        self.assertTrue(e.entrelacado)
        self.assertAlmostEqual(float(self.bom(converter(e), "dnxhd").fps), 25, places=1)

    @unittest.skipUnless("hevc_nvenc" in SIS.funciona, "sem NVENC")
    def test_placa(self):
        t = converter(gerar("gpu.mp4", X264, tam="1280x720"), O(formato="hevc", resolucao=720))
        self.bom(t, "hevc")
        self.assertEqual(t.como, "placa")
        t = converter(gerar("gpu4k.mp4", X264, tam="3840x2160", dur=1), O(formato="h264", resolucao=1080))
        self.assertEqual((self.bom(t, "h264").altura, t.como), (1080, "placa"))
        d = gerar("gpu10.mkv", ("-c:v", "libx265", "-preset", "ultrafast", "-pix_fmt", "yuv420p10le"))
        self.assertEqual(self.bom(converter(d, O(formato="hevc")), "hevc").bits, 10)
        self.assertEqual(self.bom(converter(d, O(formato="h264")), "h264").bits, 8)

    @unittest.skipIf("av1_nvenc" in SIS.funciona, "a placa grava AV1")
    def test_placa_falha_vai_para_o_processador(self):
        falso = replace(SIS, funciona=SIS.funciona | {"av1_nvenc"})
        t = converter(gerar("cai.mp4", X264), O(formato="av1"), falso)
        self.bom(t, "av1")
        self.assertEqual(t.como, "processador")
        self.assertIn("falhou", t.nota)


class Seguranca(unittest.TestCase):
    def test_nunca_sobrescreve(self):
        p = os.path.join(T, "junto")
        a = gerar("a/mesmo.mp4", X264)
        b = gerar("b/mesmo.mp4", X264, dur=1)
        os.makedirs(p)
        with open(os.path.join(p, "mesmo.mov"), "w") as f:
            f.write("do usuário")
        ts = [N.Trabalho(x, N.planejar(x, O(), SIS), p) for x in (a, b)] + \
             [N.Trabalho(a, N.planejar(a, O(edicao="studio"), SIS), p)]
        rodar(*ts)
        self.assertEqual({t.estado for t in ts}, {"feito"})
        self.assertEqual(sorted(os.listdir(p)), ["mesmo (2).mov", "mesmo (3).mov", "mesmo (4).mov", "mesmo.mov"])
        self.assertEqual(open(os.path.join(p, "mesmo.mov")).read(), "do usuário")

    def test_gravar_na_mesma_pasta_do_original(self):
        m = gerar("mesma/v.mov", X264)
        antes = open(m.caminho, "rb").read()
        t = converter(m, pasta=os.path.dirname(m.caminho))
        self.assertTrue(t.destino.endswith("v (2).mov"))
        self.assertEqual(open(m.caminho, "rb").read(), antes)

    def test_nomes_estranhos(self):
        for n in ("-y.mp4", "concat:a|b.mp4", "aspas ' \" $(x) %d.mp4", "ação ☀.mp4", "linha\nnova.mp4"):
            with self.subTest(n):
                self.assertEqual(converter(gerar(os.path.join(LINUX, n), X264, dur=1)).estado, "feito")
        longo = gerar(os.path.join(LINUX, "x" * 250 + ".mp4"), X264, dur=1)
        self.assertEqual(converter(longo).estado, "feito")

    def test_parar(self):
        m = gerar("longo.mp4", X264, tam="1920x1080", dur=20)
        ts = [N.Trabalho(m, N.planejar(m, O(), SIS), os.path.join(T, "parar")) for _ in range(3)]

        def para(f):
            while ts[0].fracao < 0.05:
                time.sleep(0.05)
            self.i = time.monotonic()
            f.parar()
        rodar(*ts, parar=para)
        self.assertLess(time.monotonic() - self.i, 9)
        self.assertEqual({t.estado for t in ts}, {"parado"})
        self.assertEqual(os.listdir(os.path.join(T, "parar")), [])

    def test_parar_um_so(self):
        m = gerar("medio.mp4", X264, tam="1280x720", dur=8)
        ts = [N.Trabalho(m, N.planejar(m, O(), SIS), os.path.join(T, "um")) for _ in range(2)]

        def para(f):
            while ts[0].estado == "fila":
                time.sleep(0.02)
            f.parar(ts[0])
        rodar(*ts, parar=para)
        self.assertEqual([t.estado for t in ts], ["parado", "feito"])

    def test_arquivos_ruins(self):
        ruim = os.path.join(T, "ruim.mp4")
        open(ruim, "wb").write(b"lixo" * 1000)
        audio = os.path.join(T, "som.m4a")
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=d=1", audio], check=True)
        for c in (ruim, audio, os.path.join(T, "naoexiste.mp4"), T):
            with self.assertRaises(N.ErroDeMidia):
                N.analisar(c)

    def test_original_cortado(self):
        m = gerar("inteiro.mkv", X264, dur=6)
        c = os.path.join(T, "cortado.mkv")
        d = open(m.caminho, "rb").read()
        open(c, "wb").write(d[:len(d) // 2])
        t = converter(N.analisar(c))
        self.assertEqual(t.estado, "feito")
        self.assertIn("mais curto", t.nota)

    def test_sem_permissao_e_sem_espaco(self):
        m = gerar("perm.mp4", X264, dur=1)
        d = os.path.join(T, "trancada")
        os.makedirs(d, exist_ok=True)
        os.chmod(d, 0o500)
        if not os.access(d, os.W_OK):
            t = converter(m, pasta=d)
            self.assertEqual(t.estado, "falhou")
            self.assertIn("permissão", t.erro)
        else:
            print("\n(aviso: este disco ignora permissões; teste de pasta trancada pulado)")
        os.chmod(d, 0o700)
        livre, N._livre = N._livre, lambda p: 1000
        try:
            t = converter(m)
        finally:
            N._livre = livre
        self.assertEqual((t.estado, "espaço" in t.erro), ("falhou", True))

    def test_original_some(self):
        m = gerar("some.mp4", X264)
        os.unlink(m.caminho)
        t = converter(m)
        self.assertEqual(t.estado, "falhou")
        self.assertEqual(parciais(), [])

    def test_miniatura(self):
        self.assertTrue(N.miniatura(gerar("mini1.mp4", X264)).startswith(b"\x89PNG"))


if __name__ == "__main__":
    print(SIS)
    try:
        unittest.main(verbosity=1, exit=True)
    finally:
        shutil.rmtree(T, ignore_errors=True)
        shutil.rmtree(LINUX, ignore_errors=True)
