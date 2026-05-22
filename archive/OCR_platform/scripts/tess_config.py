import deepdoctection as dd
import dd_core.utils.metacfg as m

IMAGE_PATH = "data/input/cTDaR_t10025.jpg"

def main():

    print("🔧 Initialisation avec Tesseract...")
    print("METACFG PATH:", m.__file__)

    analyzer = dd.get_dd_analyzer(
        config_overwrite=[
            "USE_OCR=True",
            "OCR.USE_DOCTR=False",
            "OCR.USE_TESSERACT=True",
            "OCR.USE_TEXTRACT=False",
        ]
    )

    print("🚀 Analyse en cours...\n")

    df = analyzer.analyze(
        path="data/input",
        doc_path=IMAGE_PATH
    )
    df.reset_state()

    for dp in df:
        words = dp.get_annotation(category_names=dd.LayoutType.WORD)

        print(f"{len(words)} mots détectés\n")

        for w in words[:20]:
            print(w.text, "|", round(w.score, 2))

    print("\n✅ Terminé — Tesseract utilisé.")


if __name__ == "__main__":
    main()
