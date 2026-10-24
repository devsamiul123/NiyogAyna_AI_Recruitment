import math
import re
from collections import Counter
from sqlalchemy import select
from app.modules.admin.company_documents.models import CompanyDocument, DocumentChunk


def tokenize(text):
    return Counter(re.findall(r"[^\W_]+", text.casefold(), flags=re.UNICODE))


def make_chunks(sections):
    chunks = []
    for section in sections:
        text = section["text"]
        start = 0
        while start < len(text):
            end = min(start + 1200, len(text))
            if end < len(text):
                boundary = text.rfind(" ", start + 600, end)
                if boundary > start:
                    end = boundary
            content = text[start:end].strip()
            if content:
                chunks.append({"position": len(chunks) + 1, "location": section["location"], "text": content, "terms": dict(tokenize(content))})
            if len(chunks) > 2000:
                raise ValueError("Document exceeds the 2,000-chunk limit")
            if end == len(text):
                break
            start = end - 150
    return chunks


def retrieve_sources(db, *, scope, query, document_ids=None, limit=5):
    if not scope:
        raise ValueError("A company scope is required")
    terms = set(tokenize(query))
    statement = select(DocumentChunk, CompanyDocument.filename).join(CompanyDocument).where(
        CompanyDocument.scope == scope, CompanyDocument.status == "ready",
    )
    if document_ids is not None:
        statement = statement.where(CompanyDocument.id.in_(document_ids))
    frequency = Counter()
    count = 0
    for chunk, filename in db.execute(statement).yield_per(100):
        count += 1
        frequency.update(terms.intersection(chunk.terms))
    matches = []
    for chunk, filename in db.execute(statement).yield_per(100):
        score = sum((1 + math.log(chunk.terms[term])) * math.log(1 + count / frequency[term])
                    for term in terms.intersection(chunk.terms)) / math.sqrt(max(sum(chunk.terms.values()), 1))
        if score > 0:
            matches.append({"document_id": chunk.document_id, "chunk_id": chunk.id, "filename": filename,
                            "location": chunk.location, "position": chunk.position, "text": chunk.text, "score": round(score, 6)})
            matches.sort(key=lambda item: (-item["score"], str(item["document_id"]), item["position"]))
            del matches[limit:]
    return matches
