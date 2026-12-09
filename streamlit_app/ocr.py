
import numpy as np
from PIL import Image
from rapidocr_onnxruntime import RapidOCR


def reconhecer_imagem(caminho_imagem):

    ocr = RapidOCR()

    imagem = Image.open(caminho_imagem).convert("RGB")

    imagem_array = np.array(imagem)

    resultado, _ = ocr(imagem_array)

    textos = []

    if resultado:
        for item in resultado:
            texto = item[1]
            confianca = item[2]

            textos.append({
                "texto": texto,
                "confianca": float(confianca)
            })

    return textos
