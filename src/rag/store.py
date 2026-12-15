"""Local Chroma store of successful films, and similar-film retrieval (Feature 6).

Embeddings come from Chroma's default local model (all-MiniLM-L6-v2 via ONNX);
the first build downloads it once. No API key, and telemetry is turned off.

Usage: python -m src.rag.store {build,search "<text>",similar <imdb_id>}
"""
import argparse
import json
from pathlib import Path

import chromadb
import pandas as pd
from chromadb.config import Settings
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

from src.analysis.scene_tagger import MOVIES_FILE
from src.parser.moviesum_xml import parse_moviesum_xml
from src.analysis.arc import film_arc
from src.rag.documents import ARC, STRUCTURE, SUMMARY, RagDocument, arc_note, film_documents, structural_note
from src.schemas.rag import ReferenceFilm
from src.schemas.screenplay import Scene

STORE_DIR = Path("data/processed/rag/chroma")
RECEPTION_META = Path("data/processed/reception/meta.json")
COLLECTION = "successful_films"
EXCERPT_CHARS = 200
OVERFETCH = 4  # documents fetched per requested film, before keeping one per film
BATCH = 256
COMMAND = "python -m src.rag.store"
# Test seam: None means Chroma's default local embedding model.
EMBEDDING_FUNCTION = None


def _client(path: Path) -> chromadb.ClientAPI:
    return chromadb.PersistentClient(path=path, settings=Settings(anonymized_telemetry=False))


def _embedding(embedding_function):
    return embedding_function if embedding_function is not None else DefaultEmbeddingFunction()


def build_store(documents: list[RagDocument], path: Path, embedding_function=None):
    """Recreate the collection from scratch so a rebuild never duplicates documents."""
    client = _client(path)
    if COLLECTION in [c.name for c in client.list_collections()]:
        client.delete_collection(COLLECTION)
    collection = client.create_collection(
        COLLECTION, configuration={"hnsw": {"space": "cosine"}},
        embedding_function=_embedding(embedding_function),
    )
    for start in range(0, len(documents), BATCH):
        batch = documents[start:start + BATCH]
        collection.add(ids=[d.id for d in batch], documents=[d.text for d in batch],
                       metadatas=[d.metadata for d in batch])
    return collection


def open_store(path: Path, embedding_function=None):
    if not path.exists():
        raise FileNotFoundError(f"No RAG store at {path}. Run `{COMMAND} build` first.")
    client = _client(path)
    if COLLECTION not in [c.name for c in client.list_collections()]:
        raise FileNotFoundError(f"No {COLLECTION!r} collection in {path}. Run `{COMMAND} build` first.")
    collection = client.get_collection(COLLECTION, embedding_function=_embedding(embedding_function))
    if collection.count() == 0:
        raise ValueError(f"The RAG store at {path} is empty. Run `{COMMAND} build` first.")
    return collection


def _query(collection, texts: list[str], k: int, kind: str | None, exclude: str | None) -> list[ReferenceFilm]:
    where = {"kind": kind} if kind else None
    n = min(collection.count(), k * OVERFETCH + (2 if exclude else 0))
    result = collection.query(query_texts=texts, n_results=n, where=where,
                              include=["documents", "metadatas", "distances"])
    best: dict[str, ReferenceFilm] = {}
    for documents, metadatas, distances in zip(result["documents"], result["metadatas"], result["distances"]):
        for text, meta, distance in zip(documents, metadatas, distances):
            imdb_id = meta["imdb_id"]
            if imdb_id == exclude or (imdb_id in best and best[imdb_id].distance <= distance):
                continue
            best[imdb_id] = ReferenceFilm(
                imdb_id=imdb_id, title=meta["title"], year=meta["year"], vote_average=meta["vote_average"],
                matched_on=meta["kind"], distance=float(distance), excerpt=text[:EXCERPT_CHARS],
            )
    return sorted(best.values(), key=lambda film: (film.distance, film.imdb_id))[:k]


def search(collection, text: str, k: int = 5, kind: str | None = None) -> list[ReferenceFilm]:
    return _query(collection, [text], k, kind, exclude=None)


def _alternate(lists: list[list[ReferenceFilm]], k: int) -> list[ReferenceFilm]:
    """Take each list's best, then each list's second best, and so on, skipping films already taken."""
    results: list[ReferenceFilm] = []
    seen: set[str] = set()
    for rank in range(k):
        for films in lists:
            if rank < len(films) and films[rank].imdb_id not in seen and len(results) < k:
                seen.add(films[rank].imdb_id)
                results.append(films[rank])
    return results


def similar_to_scenes(collection, scenes: list[Scene], k: int = 5,
                      arc: dict[str, float] | None = None) -> list[ReferenceFilm]:
    """References for a screenplay with no metadata (e.g. an uploaded draft): match its structure,
    alternating with arc matches when the draft's tags give an arc."""
    structure = _query(collection, [structural_note(scenes)], k, STRUCTURE, exclude=None)
    if arc is None:
        return structure
    return _alternate([structure, _query(collection, [arc_note(arc)], k, ARC, exclude=None)], k)


def similar_to_film(collection, imdb_id: str, summary: str, scenes: list[Scene], k: int = 5) -> list[ReferenceFilm]:
    """References for a dataset film from its summary, structure and (when tagged) arc, never the film itself.

    The lists alternate (summary, structure, arc) instead of merging by distance:
    structure and arc notes each share one template, so their distances are far
    smaller and would always crowd out the summary matches.
    """
    queries: list[tuple[str, str]] = []
    if summary.strip():
        queries.append((summary, SUMMARY))
    try:
        queries.append((structural_note(scenes), STRUCTURE))
    except ValueError:  # no headed scenes: summary only
        pass
    else:
        _, arc = film_arc(imdb_id, scenes)
        if arc is not None:
            queries.append((arc_note(arc), ARC))
    if not queries:
        raise ValueError(f"{imdb_id} has neither a summary nor headed scenes to search with.")
    return _alternate([_query(collection, [text], k, kind, exclude=imdb_id) for text, kind in queries], k)


def _load_movies() -> pd.DataFrame:
    if not MOVIES_FILE.exists():
        raise FileNotFoundError(f"{MOVIES_FILE} not found. Run `python -m src.data_prep.merge` first.")
    return pd.read_parquet(MOVIES_FILE, columns=["imdb_id", "title", "year", "genres", "summary", "script",
                                                 "vote_average"])


def _high_cut() -> float:
    if not RECEPTION_META.exists():
        raise FileNotFoundError(f"{RECEPTION_META} not found. Run `python -m src.reception.baseline train` first.")
    return float(json.loads(RECEPTION_META.read_text(encoding="utf-8"))["cuts"][1])


def _show(films: list[ReferenceFilm]) -> None:
    for rank, film in enumerate(films, start=1):
        year = film.year or "?"
        print(f"{rank}. {film.title} ({year}) - rating {film.vote_average:.1f}, "
              f"matched on {film.matched_on}, distance {film.distance:.3f}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog=COMMAND, description="Similar-film RAG store (local, no API calls).")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("build", help="index successful films (rebuilds from scratch)")
    find = commands.add_parser("search", help="find reference films for a text")
    find.add_argument("text")
    find.add_argument("--k", type=int, default=5)
    find.add_argument("--kind", choices=[SUMMARY, STRUCTURE, ARC])
    like = commands.add_parser("similar", help="find reference films for a dataset film")
    like.add_argument("imdb_id")
    like.add_argument("--k", type=int, default=5)
    args = parser.parse_args(argv)
    if getattr(args, "k", 1) < 1:
        parser.error("--k must be at least 1")

    if args.command == "build":
        high_cut = _high_cut()
        documents, counts = film_documents(_load_movies(), high_cut)
        build_store(documents, STORE_DIR, EMBEDDING_FUNCTION)
        print(f"Indexed {counts['documents']} documents for {counts['films']} films "
              f"(vote_average >= {high_cut:.3f}) into {STORE_DIR}")
        print(f"  without summary: {counts['no_summary']}, without structure note: {counts['no_structure']}, "
              f"with arc note: {counts['arc']}")
    elif args.command == "search":
        _show(search(open_store(STORE_DIR, EMBEDDING_FUNCTION), args.text, args.k, args.kind))
    else:
        collection = open_store(STORE_DIR, EMBEDDING_FUNCTION)
        movies = _load_movies()
        film = movies[movies["imdb_id"] == args.imdb_id]
        if film.empty:
            raise ValueError(f"No film with imdb_id {args.imdb_id!r} in {MOVIES_FILE}.")
        row = film.iloc[0]
        try:
            scenes, _ = parse_moviesum_xml(row["script"])
        except ValueError:
            scenes = []
        summary = row["summary"] if isinstance(row["summary"], str) else ""
        print(f"References for {row['title']} ({args.imdb_id}):")
        _show(similar_to_film(collection, args.imdb_id, summary, scenes, args.k))


if __name__ == "__main__":
    main()
