from __future__ import annotations

import uuid

from agent.config import get_settings
from agent.memory_system import meta as meta_store
from agent.memory_system.vector.factory import get_vector_store


def run_clustering_job(*, limit: int = 50) -> dict[str, int]:
    settings = get_settings()
    threshold = settings.memory_cluster_similarity_threshold
    records = meta_store.list_unclustered_records(limit=limit)
    if not records:
        return {"clustered": 0}

    store = get_vector_store()
    clustered = 0
    for record in records:
        ref = record.get("embedding_ref") or ""
        content = record.get("content") or ""
        if not content:
            continue
        hits = store.search(content, top_k=3)
        matched_cluster: str | None = None
        for hit in hits:
            hit_ref = f"rag:{hit.get('path')}:{hit.get('chunk_index', 0)}"
            if hit_ref == ref:
                continue
            if float(hit.get("score", 0)) < threshold:
                continue
            other = meta_store.get_record_by_ref(hit_ref)
            if other and other.get("cluster_id"):
                matched_cluster = other["cluster_id"]
                break
        cluster_id = matched_cluster or uuid.uuid4().hex[:12]
        meta_store.assign_cluster(record["id"], cluster_id)
        if matched_cluster:
            others = meta_store.list_records_in_cluster(cluster_id)
            for other in others:
                if other["id"] != record["id"]:
                    meta_store.add_link(
                        record["id"],
                        other["id"],
                        link_type="similar",
                        score=float(hits[0].get("score", 0)) if hits else 0,
                    )
        clustered += 1
    return {"clustered": clustered}
