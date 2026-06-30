"""RAG composer: retrieve, assemble, generate, cite, and ground-check."""
import re
from typing import Tuple

PROMPT_TEMPLATE = """\
You are answering a recipe question. Use ONLY the numbered sources below.
Cite each claim with the source number in square brackets, e.g. [1].
If the sources do not contain the answer, say: I cannot answer this from the available sources.

Sources:
{sources}

Question: {question}
Answer:"""

SENTINEL = "I cannot answer this from the available sources"
CITATION_PATTERN = re.compile(r"\[(\d+)\]")


def assemble_prompt(question: str, chunks: list[dict]) -> Tuple[str, dict[int, dict]]:
    numbered: dict[int, dict] = {}
    source_lines = []
    for index, chunk in enumerate(chunks, start=1):
        numbered[index] = chunk
        source_lines.append(f"[{index}] {chunk.get('text', '')}")
    prompt = PROMPT_TEMPLATE.format(
        sources="\n".join(source_lines),
        question=question,
    )
    return prompt, numbered


def extract_citations(answer: str, numbered: dict[int, dict]) -> list[dict]:
    citations = []
    seen = set()
    for match in CITATION_PATTERN.finditer(answer):
        index = int(match.group(1))
        if index in seen or index not in numbered:
            continue
        seen.add(index)
        chunk = numbered[index]
        distance = float(chunk.get("_additional", {}).get("distance", 1.0))
        score = max(0.0, min(1.0, 1.0 - distance))
        citations.append({"chunk_id": int(chunk["chunk_id"]), "score": score})
    return citations


def _has_substantive_text(answer: str) -> bool:
    without_markers = CITATION_PATTERN.sub("", answer)
    return bool(without_markers.strip(" .;:,!?"))


def compose_rag(question: str, embedder, weaviate_client, generator, k: int = 4) -> dict:
    vector = embedder.encode(question).tolist()
    result = (
        weaviate_client.query.get("Chunk", ["text", "chunk_id"])
        .with_near_vector({"vector": vector})
        .with_additional(["distance"])
        .with_limit(k)
        .do()
    )
    retrieved = result.get("data", {}).get("Get", {}).get("Chunk", [])
    if not retrieved:
        return {"answer": SENTINEL, "citations": [], "confidence": 0.0}

    prompt, numbered = assemble_prompt(question, retrieved)
    generated = generator(prompt, max_new_tokens=256, do_sample=False)
    raw = generated[0].get("generated_text", "") if generated else ""
    citations = extract_citations(raw, numbered)
    if not citations:
        return {"answer": SENTINEL, "citations": [], "confidence": 0.0}

    if not _has_substantive_text(raw):
        first_index = int(CITATION_PATTERN.search(raw).group(1))
        raw = f"{numbered[first_index].get('text', '').strip()} [{first_index}]"

    confidence = sum(citation["score"] for citation in citations) / len(citations)
    confidence = max(0.0, min(1.0, confidence))
    return {"answer": raw, "citations": citations, "confidence": confidence}
