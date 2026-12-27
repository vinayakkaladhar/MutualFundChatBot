"""Decides whether a question needs the language model, and what to show if it does."""

from dataclasses import dataclass, replace
from pathlib import Path

from mf_faq.chunks import chunks_path, load_chunks
from mf_faq.embed import Embedder
from mf_faq.generate import GenerationError, GroqModel, Usage
from mf_faq.ingest.errors import SourceError
from mf_faq.ingest.registry import Registry
from mf_faq.ingest.scheme_page import EXTRA_FIELDS
from mf_faq.respond import Answer, respond, unverified, verified
from mf_faq.retrieve import MIN_SIMILARITY, TOP_CHUNKS, Index
from mf_faq.router import Route, Router
from mf_faq.text import to_words
from mf_faq.validate import Rejected, check_draft
from mf_faq.vectors import Vectors


@dataclass(frozen=True)
class Reply:
    answer: Answer
    llm: str = "unused"  # What the model decided or how it failed, for the log
    usage: Usage = Usage()


def reply(
    question: str,
    route: Route,
    index: Index,
    index_path: Path,
    registry: Registry,
    router: Router,
    llm: GroqModel | None,
    embedder: Embedder,
    vectors: Vectors,
) -> Reply:
    """Answer a normalised question that has passed the privacy check."""
    if not route.needs_llm:
        return Reply(respond(route, index, registry))

    stored = respond(route, index, registry)
    page = index.scheme_page(str(route.scheme_id))
    # With no draft, a recognised fact is still answered with its stored text.
    fallback = unverified(page) if route.kind == "unclear_topic" else stored
    if llm is None:
        return Reply(fallback, "off")
    try:
        chunks = {
            chunk.field: chunk
            for chunk in load_chunks(chunks_path(index_path), index)
            if chunk.scheme_id == route.scheme_id
        }
        # The scheme is already known, so its name would only blur the comparison.
        topic = router.without_names(to_words(question))
        ranked = vectors.rank(index, str(route.scheme_id), embedder.embed([topic])[0])
        if route.kind != "fact" and ranked[0][1] < MIN_SIMILARITY:
            return Reply(stored, "skipped:unrelated")
        # The rules' choice comes first, but a word like "fee" can mislead them, so the model
        # also sees what the search found.
        fields = list(dict.fromkeys([*route.fields, *(field for field, _ in ranked)]))
        chosen = [chunks[field] for field in fields[: max(TOP_CHUNKS, len(route.fields))]]
        draft, usage = llm.draft(question, chosen)
    except SourceError:
        return Reply(fallback, "failed:chunks")
    except GenerationError as error:
        return Reply(fallback, f"failed:{error}")

    if draft.status in ("advisory", "performance"):
        refused = respond(replace(route, kind=draft.status), index, registry)
        return Reply(refused, draft.status, usage)
    # The rules' finding that something is not in the sources is final.
    if route.kind == "not_found" or draft.status == "not_found":
        return Reply(stored, draft.status, usage)
    cited = tuple(c.field for c in chosen if c.id in draft.source_chunk_ids)
    if (
        route.kind == "unclear_topic"
        and set(cited) & set(EXTRA_FIELDS)
        and set(draft.source_chunk_ids) <= {c.id for c in chosen}
    ):
        # check_draft cannot verify names, holdings or tax rules, so the model only picks the
        # facts and their stored text is shown.
        picked = replace(route, kind="fact", fields=cited)
        return Reply(respond(picked, index, registry), "picked", usage)
    try:
        text = check_draft(draft, chosen, router)
    except Rejected as error:
        return Reply(fallback, f"rejected:{error}", usage)
    if route.kind == "unclear_topic":
        return Reply(verified(text, page), "answer", usage)
    # For a fact question the model may correct which facts are meant, but not how they are worded.
    if set(cited) == set(route.fields):
        return Reply(stored, "answer", usage)
    corrected = replace(route, fields=cited, partial=False)
    return Reply(respond(corrected, index, registry), "corrected", usage)
