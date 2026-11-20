"""Load output/chroma/member_cards.jsonl (from export_for_chroma.py) into a persistent Chroma database.

  pip install chromadb sentence-transformers
  python3 load_to_chroma.py                       # one collection "eu_mep_cards"; one member = where={"member_id": "mNNN"}
  python3 load_to_chroma.py --per-member          # one collection per member instead ("member_m020", ...)
  python3 load_to_chroma.py --db ../chroma_eu_tpd --model intfloat/multilingual-e5-base

The texts can mix English with the original EU languages, so a multilingual embedding model is used (Chroma's default model is English-only).
Each record is one piece of evidence: the member first, then the category (evidence / plenary / web), then the evidence.

Query example:
  col = chromadb.PersistentClient("../chroma_eu_tpd").get_collection("eu_mep_cards", embedding_function=ef)
  col.query(query_texts=["who argued against stricter flavour bans?"], n_results=10, where={"category": {"$in": ["evidence", "plenary"]}})
  col.get(where={"member_id": "mNNN"})            # everything found on one member
  col.query(query_texts=["what do people criticise them for?"], n_results=8,
            where={"category": {"$in": ["comments_criticised_for", "comments_theme"]}})   # only the comment cards
"""
import argparse, json, os

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--jsonl', default=os.path.join(HERE, 'output', 'chroma', 'member_cards.jsonl'))
    ap.add_argument('--db', default=os.path.join(os.path.dirname(HERE), 'chroma_eu_tpd'), help='folder for the persistent database')
    ap.add_argument('--model', default='paraphrase-multilingual-MiniLM-L12-v2', help='sentence-transformers model (multilingual)')
    ap.add_argument('--per-member', action='store_true', help='one collection per member instead of one shared collection')
    ap.add_argument('--name', default='eu_mep_cards')
    a = ap.parse_args()

    import chromadb
    from chromadb.utils import embedding_functions
    ef = embedding_functions.SentenceTransformerEmbeddingFunction(model_name=a.model)
    client = chromadb.PersistentClient(path=a.db)
    recs = [json.loads(l) for l in open(a.jsonl, encoding='utf-8')]

    groups = {}
    for r in recs:
        key = f"member_{r['metadata']['member_id']}" if a.per_member else a.name
        groups.setdefault(key, []).append(r)
    for name, rs in groups.items():
        col = client.get_or_create_collection(name, embedding_function=ef, metadata={'hnsw:space': 'cosine'})
        for i in range(0, len(rs), 200):   # upsert = re-running replaces records with the same id
            b = rs[i:i + 200]
            col.upsert(ids=[r['id'] for r in b], documents=[r['document'] for r in b], metadatas=[r['metadata'] for r in b])
    print(f"loaded {len(recs)} records into {len(groups)} collection(s) at {a.db}")


if __name__ == '__main__':
    main()
