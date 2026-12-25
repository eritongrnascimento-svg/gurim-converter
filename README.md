# Gurim Converter

Prepara vídeos para o DaVinci Resolve no Linux, escolhendo sozinho o caminho mais rápido.

![Fila de vídeos](capturas/1-fila.png)

## O problema

No Linux, o DaVinci Resolve gratuito não abre H.264 nem H.265, e nenhuma edição abre som AAC. São os formatos de quase toda câmera, celular e gravação de tela.

## Como usar

1. Arraste os vídeos para a janela ou clique em **Adicionar**.
2. Diga se o seu Resolve é o gratuito ou o Studio e escolha o objetivo.
3. Clique em **Converter**. Os arquivos novos vão para a pasta `Convertidos`, dentro de Vídeos.

O arquivo original nunca é alterado, e nenhum arquivo existente é sobrescrito.

## O que ele faz

- Analisa cada vídeo. Se só o som atrapalha, troca só o som, sem mexer na imagem.
- Converte para DNxHR (editar), ProRes (qualidade máxima) ou AV1 e H.265 (arquivo menor).
- Deixa você mandar em tudo: codec, resolução de 720p a 4K, de 23,976 a 60 quadros por segundo, cor de 8, 10 ou 12 bits, áudio copiado ou PCM, placa ou processador.
- Testa a placa de vídeo ao abrir e só a oferece se funcionar. Se ela falhar no meio, passa para o processador e avisa.
- Confere o arquivo gravado antes de dar o nome final. Cancelar não deixa sobra.

![Predefinições, codecs e cor](capturas/2-saida.png)

![Convertendo](capturas/3-convertendo.png)

## Opções de saída

| Opção | Valores |
|---|---|
| Predefinição | 720p, 1080p, 1440p e 4K, em 30 ou 60 fps |
| Codec | DNxHR LB, SQ, HQ, HQX e 444; ProRes Proxy, LT, 422, HQ e 4444; AV1; H.265; H.264 |
| Cor | 8, 10 e 12 bits (12 bits em H.265 e AV1, no processador) |
| Quadros | 23,976, 24, 25, 29,97, 30, 50, 59,94 e 60 |
| Áudio | Automático, copiar o original, PCM 16 ou 24 bits |
| Processamento | O mais rápido, placa de vídeo, processador ou processador lento (mais compressão) |

## O que foi testado

| Item | Situação |
|---|---|
| DNxHR, ProRes, AV1 com FLAC e AV1 com Opus no DaVinci Resolve 21.1 gratuito | Abriram com imagem e som |
| Conversão com NVIDIA (RTX 3060 Ti) | Testada |
| Conversão com AMD e Intel | Não testada em placa real |
| DaVinci Resolve Studio | Não testado |

Os formatos aceitos seguem a [lista oficial do Resolve 20](https://documents.blackmagicdesign.com/SupportNotes/DaVinci_Resolve_20_Supported_Codec_List.pdf).

## Gerar o pacote e testar

```bash
bash empacotar.sh
python3 -I -B testes/testar_motor.py
bash testes/tela.sh
```

## Licença

GPL-3.0 ou posterior. Veja [LICENSE](LICENSE). Usa o FFmpeg instalado no sistema.

DaVinci Resolve é marca da Blackmagic Design Pty. Ltd., que não tem ligação com este projeto. Para instalar o Resolve, veja o [Gurim DaVinci](https://github.com/eritongrnascimento-svg/gurim-davinci).

Para relatar uma falha de segurança, veja [SECURITY.md](SECURITY.md).
