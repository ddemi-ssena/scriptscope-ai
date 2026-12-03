from pathlib import Path

from datasets import load_dataset

RAW_DIR = Path(__file__).parent / "raw"

# Hugging Face veri seti adı -> data/raw içindeki dosya öneki
DATASETS = {
    "rohitsaxena/MovieSum": "moviesum",
    "oowens/TMDB-box-office": "tmdb",
}

RAW_DIR.mkdir(parents=True, exist_ok=True)

for hf_name, prefix in DATASETS.items():
    print(f"{hf_name} indiriliyor...")
    dataset = load_dataset(hf_name)
    for split, ds in dataset.items():
        out = RAW_DIR / f"{prefix}_{split}.parquet"
        ds.to_parquet(out)
        print(f"  Kaydedildi: {out} ({ds.num_rows} satır)")

print("İndirme tamamlandı!")
