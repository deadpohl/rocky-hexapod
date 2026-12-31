"""Adapte l'export ONNX français de Pocket TTS (Kyutai) à sherpa-onnx 1.13.8.

    python3 prepare-kyutai.py DOSSIER_RECU DOSSIER_CIBLE      (pip install onnx sentencepiece numpy)

- sherpa-onnx ne connaît pas les états en float16 : ils entrent et sortent en float32 ;
- le modèle français attend un marqueur de début avant la voix de référence : il est ajouté à l'encodeur ;
- le découpage en mots est réécrit en JSON.
"""
import json
import shutil
import sys

import numpy as np
import onnx
import sentencepiece
from onnx import TensorProto, helper, numpy_helper

recu, cible = sys.argv[1], sys.argv[2]


def encodeur():
    m = onnx.load(f"{recu}/mimi_encoder.onnx")
    g = m.graph
    sortie = g.output[0].name
    for n in g.node:
        n.output[:] = ["sans_marqueur" if x == sortie else x for x in n.output]
        n.input[:] = ["sans_marqueur" if x == sortie else x for x in n.input]
    marqueur = np.load(f"{recu}/bos_before_voice.npy").astype(np.float32).reshape(1, 1, 1024)
    g.initializer.append(numpy_helper.from_array(marqueur, "marqueur"))
    g.node.append(helper.make_node("Concat", ["marqueur", "sans_marqueur"], [sortie], axis=1))
    g.output[0].CopyFrom(helper.make_tensor_value_info(sortie, TensorProto.FLOAT, [1, "n", 1024]))
    onnx.save(m, f"{cible}/encodeur.onnx")


def en_float32(source, destination):
    m = onnx.load(f"{recu}/{source}")
    g = m.graph
    demi = [v for v in [*g.input, *g.output] if v.type.tensor_type.elem_type == TensorProto.FLOAT16]
    noms = {v.name: v.name + "_f16" for v in demi}
    for n in g.node:
        n.input[:] = [noms.get(x, x) for x in n.input]
        n.output[:] = [noms.get(x, x) for x in n.output]
    entrees = {v.name for v in g.input}
    avant = [helper.make_node("Cast", [a], [b], to=TensorProto.FLOAT16) for a, b in noms.items() if a in entrees]
    apres = [helper.make_node("Cast", [b], [a], to=TensorProto.FLOAT) for a, b in noms.items() if a not in entrees]
    for v in demi:
        v.type.tensor_type.elem_type = TensorProto.FLOAT
    noeuds = [*avant, *g.node, *apres]
    del g.node[:]
    g.node.extend(noeuds)
    onnx.save(m, f"{cible}/{destination}")


encodeur()
en_float32("flow_lm_main_int8.onnx", "principal.onnx")
en_float32("mimi_decoder_int8.onnx", "decodeur.onnx")
shutil.copy(f"{recu}/flow_lm_flow_int8.onnx", f"{cible}/flux.onnx")
shutil.copy(f"{recu}/text_conditioner.onnx", f"{cible}/texte.onnx")
sp = sentencepiece.SentencePieceProcessor(model_file=f"{recu}/tokenizer.model")
mots = [sp.id_to_piece(i) for i in range(sp.get_piece_size())]
for nom, table in (("vocab", {m: i for i, m in enumerate(mots)}), ("scores", {m: sp.get_score(i) for i, m in enumerate(mots)})):
    with open(f"{cible}/{nom}.json", "w", encoding="utf-8") as f:
        json.dump(table, f, ensure_ascii=False)
